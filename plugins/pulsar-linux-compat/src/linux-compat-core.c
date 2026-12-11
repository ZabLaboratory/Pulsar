#include "linux-compat-core.h"

#include <libavfilter/avfilter.h>
#include <libavfilter/buffersink.h>
#include <libavfilter/buffersrc.h>
#include <libavutil/channel_layout.h>
#include <libavutil/frame.h>
#include <libavutil/mem.h>
#include <libavutil/opt.h>
#include <libavutil/pixfmt.h>
#include <libavutil/samplefmt.h>

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* ------------------------------------------------------------------ */
/* Audio denoise: RNNoise (48 kHz, 480-sample frames, per channel).  */
/* Same engine as the stock obs-filters noise_suppress_filter; the   */
/* sources are the fork's vendored copy, compiled in by CMake.       */
/* ------------------------------------------------------------------ */
#include <rnnoise.h>

#define PLC_RNNOISE_FRAME 480

struct plc_denoiser {
	int channels;
	int sample_rate;
	DenoiseState **states;
	float *inbuf;  /* channels * PLC_RNNOISE_FRAME, partial frame */
	uint32_t in_len;
	float *carry;  /* channels * carry_cap planar, produced samples */
	uint32_t carry_len;
	uint32_t carry_cap;
};

struct plc_denoiser *plc_denoiser_create(int sample_rate, int channels, double nr_db)
{
	(void)nr_db; /* RNNoise has no intensity knob; kept for API parity */
	if (sample_rate != 48000 || channels < 1 || channels > 8)
		return NULL;
	struct plc_denoiser *d = calloc(1, sizeof(*d));
	if (!d)
		return NULL;
	d->channels = channels;
	d->sample_rate = sample_rate;
	d->states = calloc(channels, sizeof(DenoiseState *));
	d->inbuf = calloc((size_t)channels * PLC_RNNOISE_FRAME, sizeof(float));
	if (!d->states || !d->inbuf) {
		plc_denoiser_destroy(d);
		return NULL;
	}
	for (int ch = 0; ch < channels; ch++) {
		d->states[ch] = rnnoise_create(NULL);
		if (!d->states[ch]) {
			plc_denoiser_destroy(d);
			return NULL;
		}
	}
	return d;
}

void plc_denoiser_destroy(struct plc_denoiser *d)
{
	if (!d)
		return;
	if (d->states) {
		for (int ch = 0; ch < d->channels; ch++)
			if (d->states[ch])
				rnnoise_destroy(d->states[ch]);
		free(d->states);
	}
	free(d->inbuf);
	free(d->carry);
	free(d);
}

static bool carry_append_frame(struct plc_denoiser *d)
{
	uint32_t need = d->carry_len + PLC_RNNOISE_FRAME;
	if (need > d->carry_cap) {
		uint32_t cap = need * 2;
		float *next = realloc(d->carry, (size_t)cap * d->channels * sizeof(float));
		if (!next)
			return false;
		if (d->carry && d->carry_cap) {
			for (int ch = d->channels - 1; ch > 0; ch--)
				memmove(next + (size_t)ch * cap,
					next + (size_t)ch * d->carry_cap,
					d->carry_len * sizeof(float));
		}
		d->carry = next;
		d->carry_cap = cap;
	}
	for (int ch = 0; ch < d->channels; ch++) {
		float frame[PLC_RNNOISE_FRAME];
		for (int i = 0; i < PLC_RNNOISE_FRAME; i++)
			frame[i] = d->inbuf[(size_t)ch * PLC_RNNOISE_FRAME + i] * 32768.0f;
		rnnoise_process_frame(d->states[ch], frame, frame);
		float *dst = d->carry + (size_t)ch * d->carry_cap + d->carry_len;
		for (int i = 0; i < PLC_RNNOISE_FRAME; i++)
			dst[i] = frame[i] / 32768.0f;
	}
	d->carry_len = need;
	return true;
}

bool plc_denoiser_process(struct plc_denoiser *d, float **planes, uint32_t frames)
{
	if (!d || !planes || frames == 0)
		return false;
	uint32_t consumed = 0;
	while (consumed < frames) {
		uint32_t take = PLC_RNNOISE_FRAME - d->in_len;
		if (take > frames - consumed)
			take = frames - consumed;
		for (int ch = 0; ch < d->channels; ch++)
			memcpy(d->inbuf + (size_t)ch * PLC_RNNOISE_FRAME + d->in_len,
			       planes[ch] + consumed, take * sizeof(float));
		d->in_len += take;
		consumed += take;
		if (d->in_len == PLC_RNNOISE_FRAME) {
			if (!carry_append_frame(d))
				return false;
			d->in_len = 0;
		}
	}
	/* Output is delayed by up to one RNNoise frame (10 ms); pad the
	 * warm-up with zeros so in-place processing is exact-length. */
	uint32_t take = d->carry_len < frames ? d->carry_len : frames;
	for (int ch = 0; ch < d->channels; ch++) {
		memcpy(planes[ch], d->carry + (size_t)ch * d->carry_cap,
		       take * sizeof(float));
		if (take < frames)
			memset(planes[ch] + take, 0, (frames - take) * sizeof(float));
	}
	if (d->carry_len > take) {
		for (int ch = 0; ch < d->channels; ch++)
			memmove(d->carry + (size_t)ch * d->carry_cap,
				d->carry + (size_t)ch * d->carry_cap + take,
				(d->carry_len - take) * sizeof(float));
	}
	d->carry_len -= take;
	return true;
}

/* ------------------------------------------------------------------ */
/* Video: buffer -> gblur|chromakey -> buffersink (bgra)              */
/* ------------------------------------------------------------------ */
struct plc_video_filter {
	AVFilterGraph *graph;
	AVFilterContext *src;
	AVFilterContext *sink;
	int width;
	int height;
	int64_t pts;
};

struct plc_video_filter *plc_video_filter_create(const char *kind, int width, int height,
						 double sigma)
{
	struct plc_video_filter *f = calloc(1, sizeof(*f));
	if (!f)
		return NULL;
	f->width = width;
	f->height = height;

	const AVFilter *buffer = avfilter_get_by_name("buffer");
	const AVFilter *effect = avfilter_get_by_name(kind);
	const AVFilter *buffersink = avfilter_get_by_name("buffersink");
	if (!buffer || !effect || !buffersink)
		goto fail;
	f->graph = avfilter_graph_alloc();
	if (!f->graph)
		goto fail;
	char args[256];
	snprintf(args, sizeof(args),
		 "video_size=%dx%d:pix_fmt=%d:time_base=1/60:pixel_aspect=1/1",
		 width, height, AV_PIX_FMT_BGRA);
	if (avfilter_graph_create_filter(&f->src, buffer, "in", args, NULL, f->graph) < 0)
		goto fail;
	char fx_args[128];
	if (strcmp(kind, "gblur") == 0)
		snprintf(fx_args, sizeof(fx_args), "sigma=%g:steps=1", sigma);
	else /* chromakey */
		snprintf(fx_args, sizeof(fx_args), "color=0x00FF00:similarity=0.10:blend=0.10");
	AVFilterContext *fx = NULL;
	if (avfilter_graph_create_filter(&fx, effect, kind, fx_args, NULL, f->graph) < 0)
		goto fail;
	if (avfilter_graph_create_filter(&f->sink, buffersink, "out", NULL, NULL, f->graph) < 0)
		goto fail;
	enum AVPixelFormat fmts[] = {AV_PIX_FMT_BGRA, AV_PIX_FMT_NONE};
	if (av_opt_set_int_list(f->sink, "pix_fmts", fmts, AV_PIX_FMT_NONE,
				AV_OPT_SEARCH_CHILDREN) < 0)
		goto fail;
	if (avfilter_link(f->src, 0, fx, 0) < 0 || avfilter_link(fx, 0, f->sink, 0) < 0)
		goto fail;
	if (avfilter_graph_config(f->graph, NULL) < 0)
		goto fail;
	return f;
fail:
	plc_video_filter_destroy(f);
	return NULL;
}

void plc_video_filter_destroy(struct plc_video_filter *f)
{
	if (!f)
		return;
	if (f->graph)
		avfilter_graph_free(&f->graph);
	free(f);
}

bool plc_video_filter_process(struct plc_video_filter *f, uint8_t *bgra, int stride)
{
	if (!f || !bgra)
		return false;
	AVFrame *in = av_frame_alloc();
	if (!in)
		return false;
	in->format = AV_PIX_FMT_BGRA;
	in->width = f->width;
	in->height = f->height;
	if (av_frame_get_buffer(in, 0) < 0) {
		av_frame_free(&in);
		return false;
	}
	for (int y = 0; y < f->height; y++)
		memcpy(in->data[0] + (size_t)y * in->linesize[0], bgra + (size_t)y * stride,
		       (size_t)f->width * 4);
	in->pts = f->pts++;
	int rc = av_buffersrc_add_frame_flags(f->src, in, AV_BUFFERSRC_FLAG_KEEP_REF);
	av_frame_free(&in);
	if (rc < 0)
		return false;
	AVFrame *out = av_frame_alloc();
	rc = av_buffersink_get_frame(f->sink, out);
	if (rc < 0) {
		av_frame_free(&out);
		return false;
	}
	for (int y = 0; y < f->height; y++)
		memcpy(bgra + (size_t)y * stride, out->data[0] + (size_t)y * out->linesize[0],
		       (size_t)f->width * 4);
	av_frame_free(&out);
	return true;
}

/* ------------------------------------------------------------------ */
/* BGRA -> YUY2 (BT.601 limited)                                      */
/* ------------------------------------------------------------------ */
static uint8_t clamp_u8(int v)
{
	return (uint8_t)(v < 0 ? 0 : v > 255 ? 255 : v);
}

void plc_bgra_to_yuy2(const uint8_t *bgra, int src_stride, uint8_t *dst, int dst_stride,
		      int width, int height)
{
	for (int y = 0; y < height; y++) {
		const uint8_t *s = bgra + (size_t)y * src_stride;
		uint8_t *d = dst + (size_t)y * dst_stride;
		for (int x = 0; x < width; x += 2) {
			int b0 = s[x * 4 + 0], g0 = s[x * 4 + 1], r0 = s[x * 4 + 2];
			int b1 = s[x * 4 + 4], g1 = s[x * 4 + 5], r1 = s[x * 4 + 6];
			int y0 = 16 + ((66 * r0 + 129 * g0 + 25 * b0 + 128) >> 8);
			int y1 = 16 + ((66 * r1 + 129 * g1 + 25 * b1 + 128) >> 8);
			int r = (r0 + r1) / 2, g = (g0 + g1) / 2, b = (b0 + b1) / 2;
			int u = 128 + ((-38 * r - 74 * g + 112 * b + 128) >> 8);
			int v = 128 + ((112 * r - 94 * g - 18 * b + 128) >> 8);
			d[x * 2 + 0] = clamp_u8(y0);
			d[x * 2 + 1] = clamp_u8(u);
			d[x * 2 + 2] = clamp_u8(y1);
			d[x * 2 + 3] = clamp_u8(v);
		}
	}
}

#pragma once
/*
 * linux-compat-core -- pure signal cores for the Linux replacements of
 * the Windows-only nv-filters / win-dshow functions (B5/B4, chantiers
 * 6-7).  No libobs dependency: the plugin (plugin-main.c) and the
 * CTest probe (tests/linux-compat-probe) share this exact code, so
 * the measured signal proofs exercise the shipped processing.
 *
 * Audio denoise is RNNoise (same engine as the stock obs-filters
 * noise_suppress_filter, fork-vendored sources); video blur and
 * greenscreen run through FFmpeg libavfilter graphs (gblur /
 * chromakey).
 */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* --- audio denoise (RNNoise) ---------------------------------------- */
struct plc_denoiser;

/* 48 kHz only (RNNoise native rate), planar float in/out.  Output
 * is delayed by up to one 480-sample frame; warm-up is zero-padded
 * so in-place processing always writes exactly `frames` samples. */
struct plc_denoiser *plc_denoiser_create(int sample_rate, int channels, double nr_db);
void plc_denoiser_destroy(struct plc_denoiser *d);
bool plc_denoiser_process(struct plc_denoiser *d, float **planes, uint32_t frames);

/* --- video filters (FFmpeg gblur / chromakey), BGRA packed ---------- */
struct plc_video_filter;

/* kind: "gblur" (sigma) or "chromakey" (green 0x00FF00, similarity
 * 0.10, blend 0.10 -- alpha keyed).  Fixed size per instance. */
struct plc_video_filter *plc_video_filter_create(const char *kind, int width, int height,
						 double sigma);
void plc_video_filter_destroy(struct plc_video_filter *f);
/* In-place BGRA (B,G,R,A byte order), stride in bytes. */
bool plc_video_filter_process(struct plc_video_filter *f, uint8_t *bgra, int stride);

/* --- virtual camera frame format ------------------------------------ */
/* Pack BGRA into YUY2 (V4L2_PIX_FMT_YUYV, the format the stock
 * linux-v4l2 virtualcam_output negotiates), BT.601 limited range.
 * width must be even.  dst_stride in bytes (>= width*2). */
void plc_bgra_to_yuy2(const uint8_t *bgra, int src_stride, uint8_t *dst, int dst_stride,
		      int width, int height);

#ifdef __cplusplus
}
#endif

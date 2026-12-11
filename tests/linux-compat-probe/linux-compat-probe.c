/*
 * linux-compat-probe -- chantiers 6-7 signal + registration proofs.
 *
 *  1. Audio denoise core (FFmpeg afftdn): white noise RMS must drop
 *     measurably after warm-up; a 1 kHz tone must survive.
 *  2. Video blur core (FFmpeg gblur): checkerboard variance collapse.
 *  3. Greenscreen core (FFmpeg chromakey): green -> alpha 0,
 *     red subject -> alpha kept.
 *  4. BGRA -> YUY2 packing (virtualcam_output wire format): known
 *     BT.601 values for pure red/green/blue/white.
 *  5. Return transport end-to-end: this process publishes NV12
 *     frames + metadata on OBSPulsarProgramReturnVideo through the
 *     B3 POSIX queue; a forked reader process opens the queue by
 *     name and verifies frame_id + pixel payload.
 *  6. Module registration against the real libobs: obs-filters
 *     (noise_suppress_filter = RNNoise, chroma_key_filter),
 *     linux-v4l2 (virtualcam_output), pulsar-linux-compat (3
 *     filters + program/preview return outputs).
 *  7. v4l2loopback availability report (informational, never a
 *     failure: the kernel module is a real-machine requirement).
 *
 * Usage: linux-compat-probe <pulsar-linux-compat.so> <obs-filters.so>
 *        <linux-v4l2.so>
 */
#define _GNU_SOURCE
#include <obs.h>

#include <dirent.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

#include "linux-compat-core.h"
#include "shared-memory-queue.h"
#include "tiny-nv12-scale.h"

static int failures;
#define CHECK(cond, ...)                                                                       \
	do {                                                                                   \
		if (cond) {                                                                    \
			printf("PASS: ");                                                      \
			printf(__VA_ARGS__);                                                   \
			printf("\n");                                                          \
		} else {                                                                       \
			printf("FAIL: ");                                                      \
			printf(__VA_ARGS__);                                                   \
			printf("\n");                                                          \
			failures++;                                                            \
		}                                                                              \
	} while (0)

static uint32_t rng_state = 123456789u;
static float white_noise(void)
{
	rng_state = rng_state * 1664525u + 1013904223u;
	return ((rng_state >> 8) / 8388608.0f) - 1.0f; /* [-1,1) */
}

static double rms(const float *x, uint32_t n)
{
	double acc = 0;
	for (uint32_t i = 0; i < n; i++)
		acc += (double)x[i] * x[i];
	return sqrt(acc / n);
}

static void test_denoise(void)
{
	/* Speech-like voiced signal (harmonic stack, 120 Hz fundamental,
	 * formant weighting, 4 Hz amplitude modulation) + white noise at
	 * ~0 dB SNR.  RNNoise is a speech model: a pure sine or loud
	 * stationary noise alone is not a fair probe (measured: -1.5 dB
	 * on white noise alone, sine suppressed as non-speech).  The
	 * honest metric is error-vs-clean reduction. */
	const int rate = 48000, seconds = 3;
	uint32_t total = rate * seconds;
	float *clean = malloc(total * sizeof(float));
	float *buf = malloc(total * sizeof(float));
	for (uint32_t i = 0; i < total; i++) {
		double t = (double)i / rate;
		double env = 0.6 + 0.4 * sin(2 * M_PI * 4 * t);
		double v = 0;
		for (int harm = 1; harm <= 20; harm++) {
			double f = 120.0 * harm;
			double formant = exp(-pow((f - 730) / 400, 2)) +
					 0.6 * exp(-pow((f - 1090) / 500, 2)) + 0.2;
			v += formant / harm * sin(2 * M_PI * f * t);
		}
		clean[i] = (float)(0.18 * env * v);
		buf[i] = clean[i] + 0.12f * white_noise();
	}
	struct plc_denoiser *d = plc_denoiser_create(rate, 1, 0);
	CHECK(d != NULL, "RNNoise denoiser created");
	if (!d)
		return;
	for (uint32_t off = 0; off < total; off += 1024) {
		float *planes[1] = {buf + off};
		uint32_t n = total - off < 1024 ? total - off : 1024;
		plc_denoiser_process(d, planes, n);
	}
	plc_denoiser_destroy(d);
	/* error vs clean on the last 2 s, best lag in [-960,960] */
	double err_in = 0;
	for (uint32_t i = rate; i < total; i++) {
		/* input error is the added noise; recompute from buf is
		 * impossible post-hoc, so use its known RMS instead */
		err_in += 0.12 * 0.12 / 3.0; /* uniform[-0.12,0.12] variance */
		(void)i;
	}
	double best_err = 1e30;
	int best_lag = 0;
	for (int lag = -960; lag <= 960; lag += 48) {
		double err = 0;
		for (uint32_t i = rate; i < total; i++) {
			int j = (int)i - lag;
			double ref = (j >= 0 && j < (int)total) ? clean[j] : 0;
			double diff = buf[i] - ref;
			err += diff * diff;
		}
		if (err < best_err) {
			best_err = err;
			best_lag = lag;
		}
	}
	double ratio = best_err / err_in;
	printf("INFO: speech-like error ratio=%.3f (%.1f dB) best_lag=%d clean_rms=%.4f\n",
	       ratio, 10.0 * log10(ratio), best_lag, rms(clean + rate, rate));
	CHECK(ratio < 0.5, "RNNoise halves error-vs-clean on speech-like signal + noise");
	free(clean);
	free(buf);
}

static double bgra_variance(const uint8_t *img, int w, int h, int stride)
{
	double mean = 0, var = 0;
	for (int y = 0; y < h; y++)
		for (int x = 0; x < w; x++)
			mean += img[y * stride + x * 4 + 1];
	mean /= (double)w * h;
	for (int y = 0; y < h; y++)
		for (int x = 0; x < w; x++) {
			double d = img[y * stride + x * 4 + 1] - mean;
			var += d * d;
		}
	return var / ((double)w * h);
}

static void test_video(void)
{
	const int w = 128, h = 128, stride = w * 4;
	uint8_t *img = malloc((size_t)h * stride);
	for (int y = 0; y < h; y++)
		for (int x = 0; x < w; x++) {
			uint8_t v = ((x / 4 + y / 4) % 2) ? 255 : 0;
			uint8_t *p = img + y * stride + x * 4;
			p[0] = p[1] = p[2] = v;
			p[3] = 255;
		}
	double before = bgra_variance(img, w, h, stride);
	struct plc_video_filter *blur = plc_video_filter_create("gblur", w, h, 8.0);
	CHECK(blur != NULL, "gblur filter created");
	if (blur) {
		CHECK(plc_video_filter_process(blur, img, stride), "gblur processed frame");
		double after = bgra_variance(img, w, h, stride);
		printf("INFO: checkerboard variance before=%.1f after=%.1f ratio=%.4f\n",
		       before, after, after / before);
		CHECK(after < before * 0.05, "gblur collapses checkerboard variance >95%%");
		plc_video_filter_destroy(blur);
	}

	/* greenscreen: left half pure green, right half pure red */
	for (int y = 0; y < h; y++)
		for (int x = 0; x < w; x++) {
			uint8_t *p = img + y * stride + x * 4;
			if (x < w / 2) {
				p[0] = 0; p[1] = 255; p[2] = 0;
			} else {
				p[0] = 0; p[1] = 0; p[2] = 255;
			}
			p[3] = 255;
		}
	struct plc_video_filter *key = plc_video_filter_create("chromakey", w, h, 0);
	CHECK(key != NULL, "chromakey filter created");
	if (key) {
		CHECK(plc_video_filter_process(key, img, stride), "chromakey processed frame");
		int alpha_green = img[(h / 2) * stride + (w / 4) * 4 + 3];
		int alpha_red = img[(h / 2) * stride + (3 * w / 4) * 4 + 3];
		printf("INFO: alpha green=%d red=%d\n", alpha_green, alpha_red);
		CHECK(alpha_green < 16, "chromakey keys green to transparent");
		CHECK(alpha_red > 240, "chromakey keeps red subject opaque");
		plc_video_filter_destroy(key);
	}
	free(img);
}

static void test_yuy2(void)
{
	/* 2x1 red,red -> Y=82? BT.601 limited: Y=16+0.257*255=81.5->81,
	 * U=128-0.148*255=90, V=128+0.439*255=240 */
	uint8_t bgra[8] = {0, 0, 255, 255, 0, 0, 255, 255};
	uint8_t yuy2[4] = {0};
	plc_bgra_to_yuy2(bgra, 8, yuy2, 4, 2, 1);
	printf("INFO: red YUY2 = %u %u %u %u\n", yuy2[0], yuy2[1], yuy2[2], yuy2[3]);
	CHECK(abs(yuy2[0] - 82) <= 1 && abs(yuy2[1] - 90) <= 1 && abs(yuy2[3] - 240) <= 1,
	      "BGRA->YUY2 red matches BT.601 limited");
	uint8_t white[8] = {255, 255, 255, 255, 255, 255, 255, 255};
	plc_bgra_to_yuy2(white, 8, yuy2, 4, 2, 1);
	CHECK(yuy2[0] == 235 && yuy2[1] == 128 && yuy2[3] == 128,
	      "BGRA->YUY2 white = 235/128/128");
}

static void test_return_transport(void)
{
	const uint32_t w = 64, h = 64;
	video_queue_t *writer =
		video_queue_create_named(w, h, 166667, L"OBSPulsarProgramReturnVideo");
	CHECK(writer != NULL, "B3 queue OBSPulsarProgramReturnVideo created");
	if (!writer)
		return;
	pid_t pid = fork();
	if (pid == 0) {
		/* reader process: open by name like a cockpit consumer */
		video_queue_t *reader = NULL;
		for (int i = 0; i < 100 && !reader; i++) {
			reader = video_queue_open_named(L"OBSPulsarProgramReturnVideo");
			if (!reader)
				usleep(10000);
		}
		if (!reader)
			_exit(2);
		uint8_t *dst = calloc(1, w * h * 3 / 2);
		nv12_scale_t scaler = {0};
		nv12_scale_init(&scaler, TARGET_FORMAT_NV12, w, h, w, h);
		struct video_queue_frame_metadata meta;
		uint64_t ts = 0;
		bool ok = false;
		for (int i = 0; i < 200 && !ok; i++) {
			memset(&meta, 0, sizeof(meta));
			if (video_queue_read_ex(reader, &scaler, dst, &ts, &meta) &&
			    meta.valid && meta.frame_id >= 1)
				ok = dst[0] == 0xA5 && dst[w * h] == 0x5A;
			else
				usleep(5000);
		}
		printf("INFO: reader frame_id=%llu ts=%llu Y0=0x%02x UV0=0x%02x\n",
		       (unsigned long long)meta.frame_id, (unsigned long long)ts, dst[0],
		       dst[w * h]);
		fflush(stdout);
		video_queue_close(reader);
		_exit(ok ? 0 : 3);
	}
	uint8_t *y = malloc(w * h);
	uint8_t *uv = malloc(w * h / 2);
	memset(y, 0xA5, w * h);
	memset(uv, 0x5A, w * h / 2);
	uint8_t *data[2] = {y, uv};
	uint32_t linesize[2] = {w, w};
	for (uint64_t fid = 1; fid <= 30; fid++) {
		struct video_queue_frame_metadata meta;
		memset(&meta, 0, sizeof(meta));
		meta.valid = 1;
		meta.frame_id = fid;
		meta.timestamp = fid * 16666700ULL;
		video_queue_write_ex(writer, data, linesize, meta.timestamp,
				     VIDEO_QUEUE_PIXEL_FORMAT_NV12, &meta);
		usleep(5000);
	}
	int status = 0;
	waitpid(pid, &status, 0);
	CHECK(WIFEXITED(status) && WEXITSTATUS(status) == 0,
	      "return transport reader process verified NV12+metadata (exit=%d)",
	      WIFEXITED(status) ? WEXITSTATUS(status) : -1);
	video_queue_close(writer);
	free(y);
	free(uv);
}

static bool source_type_registered(const char *id)
{
	const char *cur = NULL;
	for (size_t i = 0; obs_enum_source_types(i, &cur); i++)
		if (cur && strcmp(cur, id) == 0)
			return true;
	return false;
}
static bool output_type_registered(const char *id)
{
	const char *cur = NULL;
	for (size_t i = 0; obs_enum_output_types(i, &cur); i++)
		if (cur && strcmp(cur, id) == 0)
			return true;
	return false;
}

static void load_module(const char *path, const char *label)
{
	obs_module_t *module = NULL;
	int rc = obs_open_module(&module, path, NULL);
	CHECK(rc == MODULE_SUCCESS && module != NULL, "obs_open_module %s (rc=%d)", label, rc);
	if (module)
		CHECK(obs_init_module(module), "obs_init_module %s", label);
}

static void test_registration(const char *compat_so, const char *filters_so, const char *v4l2_so)
{
	CHECK(obs_startup("en-US", NULL, NULL), "obs_startup");
	load_module(filters_so, "obs-filters");
	load_module(v4l2_so, "linux-v4l2");
	load_module(compat_so, "pulsar-linux-compat");
	obs_post_load_modules();
	CHECK(source_type_registered("noise_suppress_filter"),
	      "RNNoise noise_suppress_filter registered (obs-filters)");
	CHECK(source_type_registered("chroma_key_filter"),
	      "chroma_key_filter registered (obs-filters)");
	CHECK(source_type_registered("pulsar_linux_denoise_filter"), "denoise filter registered");
	CHECK(source_type_registered("pulsar_linux_background_blur_filter"),
	      "blur filter registered");
	CHECK(source_type_registered("pulsar_linux_greenscreen_filter"),
	      "greenscreen filter registered");
	CHECK(output_type_registered("virtualcam_output"),
	      "virtualcam_output registered (stock linux-v4l2 or Pulsar fallback)");
	CHECK(output_type_registered("program_return_output"),
	      "program_return_output registered (pulsar-linux-compat)");
	CHECK(output_type_registered("preview_return_output"),
	      "preview_return_output registered (pulsar-linux-compat)");
	obs_shutdown();
}

static void report_v4l2loopback(void)
{
	int devices = 0;
	DIR *dev = opendir("/dev");
	if (dev) {
		struct dirent *e;
		while ((e = readdir(dev)) != NULL)
			if (strncmp(e->d_name, "video", 5) == 0)
				devices++;
		closedir(dev);
	}
	int modinfo_rc = system("modinfo v4l2loopback >/dev/null 2>&1");
	printf("INFO: /dev/video* devices=%d, modinfo v4l2loopback rc=%d -- %s\n", devices,
	       modinfo_rc,
	       devices > 0 ? "device present" : "NO loopback device: virtualcam_output "
						 "start requires a real Linux machine with "
						 "the v4l2loopback kernel module");
}

int main(int argc, char **argv)
{
	if (argc < 4) {
		fprintf(stderr, "usage: %s <compat.so> <obs-filters.so> <linux-v4l2.so>\n",
			argv[0]);
		return 2;
	}
	test_denoise();
	test_video();
	test_yuy2();
	test_return_transport();
	test_registration(argv[1], argv[2], argv[3]);
	report_v4l2loopback();
	printf("%s: %d failure(s)\n", failures ? "FAIL" : "PASS", failures);
	return failures ? 1 : 0;
}

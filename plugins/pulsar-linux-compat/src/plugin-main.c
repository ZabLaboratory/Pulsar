/*
 * pulsar-linux-compat -- Linux-only replacements for the two
 * Windows-only function families abandoned in the v1 socle:
 *
 *   B5 nv-filters (patches 0060-0064, NVIDIA Broadcast SDK):
 *     - pulsar_linux_denoise_filter        (FFmpeg afftdn fallback;
 *       preferred speech denoise = stock obs-filters
 *       noise_suppress_filter / RNNoise, see README map)
 *     - pulsar_linux_background_blur_filter (FFmpeg gblur, CPU async)
 *     - pulsar_linux_greenscreen_filter     (FFmpeg chromakey, CPU
 *       async; GPU equivalent = stock chroma_key_filter)
 *     Autoframe / eye-contact / video denoise have no Linux
 *     equivalent wired here -- documented gap, not simulated.
 *
 *   B4 win-dshow return transport:
 *     - program_return_output / preview_return_output, same ids and
 *       queue names as win-dshow (OBSPulsarProgramReturnVideo /
 *       OBSPulsarPreviewReturnVideo), NV12 frames published through
 *       the POSIX shared-memory-queue backend (patch 0068, B3).
 *     The virtual camera itself is NOT reimplemented: the stock
 *     linux-v4l2 plugin registers virtualcam_output (YUYV into a
 *     v4l2loopback device) under the exact id the frontend stub
 *     already creates.  This plugin only adds what Linux lacked.
 *
 * Windows builds never compile this file (CMake returns early), so
 * the 15 January live path is untouched.
 */
#include <obs-module.h>
#include <util/platform.h>
#include <util/threading.h>

#include <errno.h>
#include <fcntl.h>
#include <linux/videodev2.h>
#include <stdio.h>
#include <sys/ioctl.h>
#include <unistd.h>

#include <string.h>
#include <wchar.h>

#include "linux-compat-core.h"
#include "shared-memory-queue.h"

OBS_DECLARE_MODULE()
OBS_MODULE_AUTHOR("Pulsar")
OBS_MODULE_USE_DEFAULT_LOCALE("pulsar-linux-compat", "en-US")

const char *obs_module_name(void)
{
	return "pulsar-linux-compat";
}
const char *obs_module_description(void)
{
	return "Linux replacements: FFmpeg denoise/blur/greenscreen filters + "
	       "Program/Preview return outputs over POSIX shared-memory queues";
}

/* ------------------------------------------------------------------ */
/* Audio denoise filter (afftdn)                                      */
/* ------------------------------------------------------------------ */
struct denoise_data {
	obs_source_t *source;
	struct plc_denoiser *denoiser;
	int channels;
	double nr_db;
};

static const char *denoise_name(void *unused)
{
	UNUSED_PARAMETER(unused);
	return "Pulsar Linux Denoise (RNNoise)";
}

static void denoise_update(void *data, obs_data_t *settings)
{
	struct denoise_data *d = data;
	double nr = obs_data_get_double(settings, "noise_reduction");
	if (nr <= 0.0)
		nr = 12.0;
	if (nr != d->nr_db) {
		d->nr_db = nr;
		plc_denoiser_destroy(d->denoiser);
		d->denoiser = NULL; /* recreated lazily at stream rate */
	}
}

static void *denoise_create(obs_data_t *settings, obs_source_t *source)
{
	struct denoise_data *d = bzalloc(sizeof(*d));
	d->source = source;
	d->nr_db = 12.0;
	denoise_update(d, settings);
	return d;
}

static void denoise_destroy(void *data)
{
	struct denoise_data *d = data;
	plc_denoiser_destroy(d->denoiser);
	bfree(d);
}

static struct obs_audio_data *denoise_filter_audio(void *data, struct obs_audio_data *audio)
{
	struct denoise_data *d = data;
	struct obs_audio_info oai;
	if (!obs_get_audio_info(&oai))
		return audio;
	int channels = (int)get_audio_channels(oai.speakers);
	if (!d->denoiser || channels != d->channels) {
		plc_denoiser_destroy(d->denoiser);
		d->channels = channels;
		d->denoiser = plc_denoiser_create((int)oai.samples_per_sec, channels, d->nr_db);
		if (!d->denoiser) {
			blog(LOG_WARNING, "[pulsar-linux-compat] RNNoise creation failed (48 kHz required)");
			return audio;
		}
	}
	plc_denoiser_process(d->denoiser, (float **)audio->data, audio->frames);
	return audio;
}

static obs_properties_t *denoise_properties(void *data)
{
	UNUSED_PARAMETER(data);
	obs_properties_t *props = obs_properties_create();
	obs_properties_add_float_slider(props, "noise_reduction", "Noise reduction (unused by RNNoise, kept for parity)",
					0.01, 97.0, 0.5);
	return props;
}

static void denoise_defaults(obs_data_t *settings)
{
	obs_data_set_default_double(settings, "noise_reduction", 12.0);
}

static struct obs_source_info denoise_info = {
	.id = "pulsar_linux_denoise_filter",
	.type = OBS_SOURCE_TYPE_FILTER,
	.output_flags = OBS_SOURCE_AUDIO,
	.get_name = denoise_name,
	.create = denoise_create,
	.destroy = denoise_destroy,
	.update = denoise_update,
	.get_defaults = denoise_defaults,
	.get_properties = denoise_properties,
	.filter_audio = denoise_filter_audio,
};

/* ------------------------------------------------------------------ */
/* Video async filters (gblur / chromakey, BGRA)                     */
/* ------------------------------------------------------------------ */
struct video_fx_data {
	obs_source_t *source;
	const char *kind; /* "gblur" or "chromakey" */
	struct plc_video_filter *filter;
	uint32_t width;
	uint32_t height;
	double sigma;
};

static const char *blur_name(void *unused)
{
	UNUSED_PARAMETER(unused);
	return "Pulsar Linux Background Blur (FFmpeg gblur)";
}
static const char *greenscreen_name(void *unused)
{
	UNUSED_PARAMETER(unused);
	return "Pulsar Linux Greenscreen (FFmpeg chromakey)";
}

static void *video_fx_create_common(obs_data_t *settings, obs_source_t *source, const char *kind)
{
	struct video_fx_data *d = bzalloc(sizeof(*d));
	d->source = source;
	d->kind = kind;
	d->sigma = obs_data_get_double(settings, "sigma");
	if (d->sigma <= 0.0)
		d->sigma = 8.0;
	return d;
}
static void *blur_create(obs_data_t *settings, obs_source_t *source)
{
	return video_fx_create_common(settings, source, "gblur");
}
static void *greenscreen_create(obs_data_t *settings, obs_source_t *source)
{
	return video_fx_create_common(settings, source, "chromakey");
}

static void video_fx_destroy(void *data)
{
	struct video_fx_data *d = data;
	plc_video_filter_destroy(d->filter);
	bfree(d);
}

static void video_fx_update(void *data, obs_data_t *settings)
{
	struct video_fx_data *d = data;
	double sigma = obs_data_get_double(settings, "sigma");
	if (sigma > 0.0 && sigma != d->sigma) {
		d->sigma = sigma;
		plc_video_filter_destroy(d->filter);
		d->filter = NULL;
		d->width = d->height = 0;
	}
}

static struct obs_source_frame *video_fx_filter_video(void *data, struct obs_source_frame *frame)
{
	struct video_fx_data *d = data;
	if (frame->format != VIDEO_FORMAT_BGRA) {
		/* Async CPU path is BGRA-only; other formats pass through
		 * untouched rather than being corrupted.  Camera sources
		 * on Linux deliver BGRA after libobs conversion when the
		 * filter is attached in a BGRA scene; NV12 sources should
		 * use the stock GPU chroma_key_filter instead. */
		return frame;
	}
	if (!d->filter || d->width != frame->width || d->height != frame->height) {
		plc_video_filter_destroy(d->filter);
		d->width = frame->width;
		d->height = frame->height;
		d->filter = plc_video_filter_create(d->kind, (int)frame->width,
						    (int)frame->height, d->sigma);
		if (!d->filter) {
			blog(LOG_WARNING, "[pulsar-linux-compat] %s graph creation failed",
			     d->kind);
			return frame;
		}
	}
	plc_video_filter_process(d->filter, frame->data[0], (int)frame->linesize[0]);
	return frame;
}

static obs_properties_t *blur_properties(void *data)
{
	UNUSED_PARAMETER(data);
	obs_properties_t *props = obs_properties_create();
	obs_properties_add_float_slider(props, "sigma", "Blur sigma (gblur)", 0.1, 50.0, 0.5);
	return props;
}
static void blur_defaults(obs_data_t *settings)
{
	obs_data_set_default_double(settings, "sigma", 8.0);
}

static struct obs_source_info blur_info = {
	.id = "pulsar_linux_background_blur_filter",
	.type = OBS_SOURCE_TYPE_FILTER,
	.output_flags = OBS_SOURCE_VIDEO,
	.get_name = blur_name,
	.create = blur_create,
	.destroy = video_fx_destroy,
	.update = video_fx_update,
	.get_defaults = blur_defaults,
	.get_properties = blur_properties,
	.filter_video = video_fx_filter_video,
};

static struct obs_source_info greenscreen_info = {
	.id = "pulsar_linux_greenscreen_filter",
	.type = OBS_SOURCE_TYPE_FILTER,
	.output_flags = OBS_SOURCE_VIDEO,
	.get_name = greenscreen_name,
	.create = greenscreen_create,
	.destroy = video_fx_destroy,
	.update = video_fx_update,
	.filter_video = video_fx_filter_video,
};

/* ------------------------------------------------------------------ */
/* Program/Preview return outputs (B3 POSIX queue)                    */
/* ------------------------------------------------------------------ */
struct return_data {
	obs_output_t *output;
	video_queue_t *vq;
	wchar_t queue_name[64];
	uint64_t frame_id;
	volatile bool active;
	volatile bool stopping;
};

static const char *program_return_name(void *unused)
{
	UNUSED_PARAMETER(unused);
	return "Pulsar Program Return (Linux shared-memory)";
}
static const char *preview_return_name(void *unused)
{
	UNUSED_PARAMETER(unused);
	return "Pulsar Preview Return (Linux shared-memory)";
}

static void *return_create_common(obs_data_t *settings, obs_output_t *output,
				  const wchar_t *default_queue)
{
	struct return_data *d = bzalloc(sizeof(*d));
	d->output = output;
	const char *override = obs_data_get_string(settings, "queue_name");
	if (override && *override) {
		size_t i = 0;
		for (; override[i] && i < 63; i++)
			d->queue_name[i] = (wchar_t)(unsigned char)override[i];
		d->queue_name[i] = 0;
	} else {
		wcsncpy(d->queue_name, default_queue, 63);
	}
	return d;
}
static void *program_return_create(obs_data_t *settings, obs_output_t *output)
{
	return return_create_common(settings, output, L"OBSPulsarProgramReturnVideo");
}
static void *preview_return_create(obs_data_t *settings, obs_output_t *output)
{
	return return_create_common(settings, output, L"OBSPulsarPreviewReturnVideo");
}

static void return_destroy(void *data)
{
	struct return_data *d = data;
	video_queue_close(d->vq);
	bfree(d);
}

static bool return_start(void *data)
{
	struct return_data *d = data;
	uint32_t width = obs_output_get_width(d->output);
	uint32_t height = obs_output_get_height(d->output);
	if (width == 0 || height == 0) {
		blog(LOG_WARNING, "[pulsar-linux-compat] return output has no size");
		return false;
	}
	struct obs_video_info ovi;
	obs_get_video_info(&ovi);
	uint64_t interval = ovi.fps_num ? ovi.fps_den * 10000000ULL / ovi.fps_num : 166667ULL;

	d->vq = video_queue_create_named(width, height, interval, d->queue_name);
	if (!d->vq) {
		blog(LOG_WARNING,
		     "[pulsar-linux-compat] video_queue_create_named failed (queue busy?)");
		return false;
	}
	struct video_scale_info vsi = {0};
	vsi.format = VIDEO_FORMAT_NV12;
	vsi.width = width;
	vsi.height = height;
	obs_output_set_video_conversion(d->output, &vsi);
	d->frame_id = 0;
	os_atomic_set_bool(&d->stopping, false);
	os_atomic_set_bool(&d->active, true);
	blog(LOG_INFO, "[pulsar-linux-compat] return output started %ux%u", width, height);
	obs_output_begin_data_capture(d->output, 0);
	return true;
}

static void return_deactivate(struct return_data *d)
{
	obs_output_end_data_capture(d->output);
	video_queue_close(d->vq);
	d->vq = NULL;
	os_atomic_set_bool(&d->active, false);
	os_atomic_set_bool(&d->stopping, false);
	blog(LOG_INFO, "[pulsar-linux-compat] return output stopped");
}

static void return_stop(void *data, uint64_t ts)
{
	struct return_data *d = data;
	UNUSED_PARAMETER(ts);
	os_atomic_set_bool(&d->stopping, true);
	/* If no further frame arrives to observe `stopping`, the queue
	 * is closed on destroy; mirrors win-dshow virtualcam.c. */
}

static void return_raw_video(void *param, struct video_data *frame)
{
	struct return_data *d = param;
	if (!d->vq || !os_atomic_load_bool(&d->active))
		return;
	if (os_atomic_load_bool(&d->stopping)) {
		return_deactivate(d);
		return;
	}
	struct video_queue_frame_metadata metadata;
	memset(&metadata, 0, sizeof(metadata));
	metadata.valid = 1;
	metadata.frame_id = ++d->frame_id;
	metadata.timestamp = frame->timestamp;
	metadata.pts_ns = frame->timestamp;
	video_queue_write_ex(d->vq, frame->data, frame->linesize, frame->timestamp,
			     VIDEO_QUEUE_PIXEL_FORMAT_NV12, &metadata);
}

static struct obs_output_info program_return_info = {
	.id = "program_return_output",
	.flags = OBS_OUTPUT_VIDEO,
	.get_name = program_return_name,
	.create = program_return_create,
	.destroy = return_destroy,
	.start = return_start,
	.stop = return_stop,
	.raw_video = return_raw_video,
};

static struct obs_output_info preview_return_info = {
	.id = "preview_return_output",
	.flags = OBS_OUTPUT_VIDEO,
	.get_name = preview_return_name,
	.create = preview_return_create,
	.destroy = return_destroy,
	.start = return_start,
	.stop = return_stop,
	.raw_video = return_raw_video,
};


/* ------------------------------------------------------------------ */
/* Virtual camera fallback (v4l2loopback)                             */
/*                                                                    */
/* The stock linux-v4l2 plugin registers virtualcam_output only     */
/* when loopback_module_available() (module loaded or modinfo       */
/* found).  On a machine without v4l2loopback the type is absent    */
/* and the frontend stub cannot even create the output.  This       */
/* fallback registers the same id in obs_module_post_load ONLY if   */
/* nobody else did: on a properly provisioned machine the stock     */
/* output wins and this code never registers.  Start scans          */
/* /dev/video* for a V4L2_CAP_VIDEO_OUTPUT device (or the           */
/* device_path setting), negotiates YUYV, and writes raw frames.    */
/* Without the kernel module, start fails cleanly with the exact    */
/* reason in the log -- it never pretends a camera exists.          */
/* ------------------------------------------------------------------ */
struct vcam_data {
	obs_output_t *output;
	int device;
	uint32_t frame_size;
	char device_path[64];
};

static const char *vcam_name(void *unused)
{
	UNUSED_PARAMETER(unused);
	return "Virtual Camera Output (Pulsar v4l2loopback fallback)";
}

static void *vcam_create(obs_data_t *settings, obs_output_t *output)
{
	struct vcam_data *d = bzalloc(sizeof(*d));
	d->output = output;
	d->device = -1;
	const char *path = obs_data_get_string(settings, "device_path");
	if (path && *path)
		snprintf(d->device_path, sizeof(d->device_path), "%s", path);
	return d;
}

static void vcam_destroy(void *data)
{
	struct vcam_data *d = data;
	if (d->device >= 0)
		close(d->device);
	bfree(d);
}

static bool vcam_try_device(struct vcam_data *d, const char *path, uint32_t width,
			    uint32_t height)
{
	int fd = open(path, O_RDWR);
	if (fd < 0)
		return false;
	struct v4l2_capability cap;
	if (ioctl(fd, VIDIOC_QUERYCAP, &cap) < 0 ||
	    !(cap.device_caps & V4L2_CAP_VIDEO_OUTPUT)) {
		close(fd);
		return false;
	}
	struct v4l2_format format;
	memset(&format, 0, sizeof(format));
	format.type = V4L2_BUF_TYPE_VIDEO_OUTPUT;
	format.fmt.pix.width = width;
	format.fmt.pix.height = height;
	format.fmt.pix.pixelformat = V4L2_PIX_FMT_YUYV;
	format.fmt.pix.sizeimage = width * height * 2;
	if (ioctl(fd, VIDIOC_S_FMT, &format) < 0) {
		blog(LOG_WARNING, "[pulsar-linux-compat] VIDIOC_S_FMT YUYV failed on %s: %s",
		     path, strerror(errno));
		close(fd);
		return false;
	}
	d->device = fd;
	d->frame_size = width * height * 2;
	blog(LOG_INFO, "[pulsar-linux-compat] virtual camera on %s (%ux%u YUYV)", path, width,
	     height);
	return true;
}

static bool vcam_start(void *data)
{
	struct vcam_data *d = data;
	uint32_t width = obs_output_get_width(d->output);
	uint32_t height = obs_output_get_height(d->output);
	if (width == 0 || height == 0) {
		blog(LOG_WARNING, "[pulsar-linux-compat] virtualcam has no size/media");
		return false;
	}
	bool ok = false;
	if (d->device_path[0]) {
		ok = vcam_try_device(d, d->device_path, width, height);
	} else {
		for (int i = 0; i < 32 && !ok; i++) {
			char path[32];
			snprintf(path, sizeof(path), "/dev/video%d", i);
			ok = vcam_try_device(d, path, width, height);
		}
	}
	if (!ok) {
		blog(LOG_WARNING,
		     "[pulsar-linux-compat] no v4l2loopback output device found: "
		     "load the kernel module on this machine "
		     "(modprobe v4l2loopback exclusive_caps=1 "
		     "card_label='OBS Virtual Camera')");
		return false;
	}
	struct video_scale_info vsi = {0};
	vsi.format = VIDEO_FORMAT_YUY2;
	vsi.width = width;
	vsi.height = height;
	obs_output_set_video_conversion(d->output, &vsi);
	obs_output_begin_data_capture(d->output, 0);
	return true;
}

static void vcam_stop(void *data, uint64_t ts)
{
	struct vcam_data *d = data;
	UNUSED_PARAMETER(ts);
	obs_output_end_data_capture(d->output);
	if (d->device >= 0) {
		close(d->device);
		d->device = -1;
	}
}

static void vcam_raw_video(void *param, struct video_data *frame)
{
	struct vcam_data *d = param;
	if (d->device < 0)
		return;
	uint32_t remaining = d->frame_size;
	const uint8_t *p = frame->data[0];
	while (remaining > 0) {
		ssize_t written = write(d->device, p, remaining);
		if (written <= 0)
			break;
		p += written;
		remaining -= (uint32_t)written;
	}
}

static struct obs_output_info vcam_fallback_info = {
	.id = "virtualcam_output",
	.flags = OBS_OUTPUT_VIDEO,
	.get_name = vcam_name,
	.create = vcam_create,
	.destroy = vcam_destroy,
	.start = vcam_start,
	.stop = vcam_stop,
	.raw_video = vcam_raw_video,
};

void obs_module_post_load(void)
{
	const char *id = NULL;
	for (size_t i = 0; obs_enum_output_types(i, &id); i++) {
		if (id && strcmp(id, "virtualcam_output") == 0) {
			blog(LOG_INFO, "[pulsar-linux-compat] virtualcam_output already "
				       "registered (stock linux-v4l2); fallback stays out");
			return;
		}
	}
	obs_register_output(&vcam_fallback_info);
	blog(LOG_WARNING, "[pulsar-linux-compat] virtualcam_output fallback registered "
			  "(v4l2loopback not detected by linux-v4l2)");
}

bool obs_module_load(void)
{
	obs_register_source(&denoise_info);
	obs_register_source(&blur_info);
	obs_register_source(&greenscreen_info);
	obs_register_output(&program_return_info);
	obs_register_output(&preview_return_info);
	blog(LOG_INFO, "[pulsar-linux-compat] loaded: denoise/blur/greenscreen filters, "
		       "program/preview return outputs");
	return true;
}

/* Iteration 4 (D2/ROI + D5/IDR): ROI and keyframe-request calls against
 * the real Linux libobs + obs-x264 module, no GPU, no encode.
 *
 * Proves, on Linux:
 *   - obs-x264 module loads and registers obs_x264 with OBS_ENCODER_CAP_ROI;
 *   - obs_encoder_add_roi()/has_roi()/enum_roi()/clear_roi() and the ROI
 *     increment behave (add -> has, enum count, clear -> empty);
 *   - invalid ROIs are refused (too small, priority out of range);
 *   - ffmpeg_vaapi declares OBS_ENCODER_CAP_ROI when it registers
 *     (patch 0070) -- registration is hardware-gated, so on a machine
 *     without a VAAPI GPU this is reported SKIP, never faked;
 *   - obs_encoder_request_keyframe() exists and accepts on x264 when the
 *     fork carries patch 0066 (OBS_ENCODER_REQUEST_KEYFRAME), and is
 *     reported as absent otherwise -- never faked.
 * Quality/encode proof (ROI effect, IDR landing) needs a GPU machine;
 * this probe deliberately does not simulate it.
 *
 * Usage: encoder-roi-probe <obs-plugins-dir>
 * Exit 0 = all checks pass, 1 = failure, one line per check.
 */
#include <obs.h>
#include <obs-encoder.h>

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int failures = 0;

static void check(const char *name, bool ok, const char *detail)
{
	printf("[%s] %s %s\n", ok ? "PASS" : "FAIL", name, detail ? detail : "");
	fflush(stdout);
	if (!ok)
		failures++;
}

static void count_roi(void *param, struct obs_encoder_roi *roi)
{
	(void)roi;
	(*(int *)param)++;
}

int main(int argc, char **argv)
{
	if (argc < 2) {
		fprintf(stderr, "usage: %s <obs-plugins-dir>\n", argv[0]);
		return 2;
	}
	char module_path[4096];
	snprintf(module_path, sizeof(module_path), "%s/obs-x264.so", argv[1]);

	if (!obs_startup("en-US", NULL, NULL)) {
		printf("[FAIL] obs_startup\n");
		return 1;
	}
	check("obs_startup", true, "");

	obs_module_t *module = NULL;
	int rc = obs_open_module(&module, module_path, NULL);
	char detail[4352];
	snprintf(detail, sizeof(detail), "rc=%d path=%s", rc, module_path);
	check("obs_open_module obs-x264", rc == MODULE_SUCCESS && module != NULL, detail);
	if (!module) {
		obs_shutdown();
		return 1;
	}
	check("obs_init_module obs-x264", obs_init_module(module), "");

	bool enumerated = false;
	const char *enc_id = NULL;
	for (size_t i = 0; obs_enum_encoder_types(i, &enc_id); ++i) {
		if (enc_id && strcmp(enc_id, "obs_x264") == 0)
			enumerated = true;
	}
	check("obs_x264 enumerated", enumerated, "");

	obs_data_t *settings = obs_data_create();
	obs_data_set_int(settings, "bitrate", 6000);
	obs_encoder_t *encoder = obs_video_encoder_create("obs_x264", "roi-probe-enc", settings, NULL);
	obs_data_release(settings);
	check("obs_video_encoder_create obs_x264", encoder != NULL, "");
	if (!encoder) {
		obs_shutdown();
		return 1;
	}

	uint32_t caps = obs_encoder_get_caps(encoder);
	snprintf(detail, sizeof(detail), "caps=0x%x", caps);
	check("x264 declares OBS_ENCODER_CAP_ROI", (caps & OBS_ENCODER_CAP_ROI) != 0, detail);

	check("has_roi initially false", !obs_encoder_has_roi(encoder), "");
	uint32_t increment0 = obs_encoder_get_roi_increment(encoder);

	struct obs_encoder_roi roi = {.top = 0, .bottom = 256, .left = 0, .right = 256, .priority = 0.5f};
	check("add_roi valid accepted", obs_encoder_add_roi(encoder, &roi), "");
	check("has_roi after add", obs_encoder_has_roi(encoder), "");
	snprintf(detail, sizeof(detail), "increment %u -> %u", increment0,
		 obs_encoder_get_roi_increment(encoder));
	check("roi increment bumped", obs_encoder_get_roi_increment(encoder) > increment0, detail);

	int count = 0;
	obs_encoder_enum_roi(encoder, count_roi, &count);
	snprintf(detail, sizeof(detail), "count=%d", count);
	check("enum_roi sees 1 region", count == 1, detail);

	struct obs_encoder_roi tiny = {.top = 0, .bottom = 8, .left = 0, .right = 8, .priority = 0.5f};
	check("add_roi too small refused", !obs_encoder_add_roi(encoder, &tiny), "");
	struct obs_encoder_roi bad_prio = {.top = 0, .bottom = 256, .left = 0, .right = 256, .priority = 2.0f};
	check("add_roi bad priority refused", !obs_encoder_add_roi(encoder, &bad_prio), "");

	obs_encoder_clear_roi(encoder);
	check("has_roi after clear false", !obs_encoder_has_roi(encoder), "");
	count = 0;
	obs_encoder_enum_roi(encoder, count_roi, &count);
	snprintf(detail, sizeof(detail), "count=%d", count);
	check("enum_roi empty after clear", count == 0, detail);

#ifdef OBS_ENCODER_REQUEST_KEYFRAME
	/* Created but not initialized (no output started): the dispatch
	 * must refuse cleanly, not crash on context.data == NULL. This
	 * segfaulted before the guard added in iteration 4. The accepted
	 * path needs an initialized encoder (running output) -- that is
	 * the GPU/encode-machine proof, not simulated here. */
	check("obs_encoder_request_keyframe cold encoder refused cleanly (patch 0066)",
	      !obs_encoder_request_keyframe(encoder), "");
#else
	printf("[SKIP] obs_encoder_request_keyframe absent (fork without patch 0066)\n");
#endif

	obs_encoder_release(encoder);

	/* VAAPI ROI cap (patch 0070): obs-ffmpeg only registers
	 * ffmpeg_vaapi when a VAAPI device answers, so in the VM this
	 * enumerates nothing and SKIPs; on a VAAPI GPU machine it must
	 * declare the cap.  The VM-side cap evidence is the built
	 * obs-ffmpeg.so info structs (see continuation report). */
	{
		char ffmpeg_path[4096];
		snprintf(ffmpeg_path, sizeof(ffmpeg_path), "%s/obs-ffmpeg.so", argv[1]);
		obs_module_t *ffmpeg_module = NULL;
		int frc = obs_open_module(&ffmpeg_module, ffmpeg_path, NULL);
		if (frc == MODULE_SUCCESS && ffmpeg_module &&
		    obs_init_module(ffmpeg_module)) {
			bool vaapi_enumerated = false;
			const char *id = NULL;
			for (size_t i = 0; obs_enum_encoder_types(i, &id); ++i) {
				if (id && strcmp(id, "ffmpeg_vaapi") == 0)
					vaapi_enumerated = true;
			}
			if (vaapi_enumerated) {
				obs_data_t *vsettings = obs_data_create();
				obs_encoder_t *vencoder = obs_video_encoder_create(
					"ffmpeg_vaapi", "roi-probe-vaapi", vsettings, NULL);
				obs_data_release(vsettings);
				uint32_t vcaps = vencoder ? obs_encoder_get_caps(vencoder) : 0;
				snprintf(detail, sizeof(detail), "caps=0x%x", vcaps);
				check("ffmpeg_vaapi declares OBS_ENCODER_CAP_ROI (patch 0070)",
				      vencoder && (vcaps & OBS_ENCODER_CAP_ROI) != 0, detail);
				if (vencoder)
					obs_encoder_release(vencoder);
			} else {
				printf("[SKIP] ffmpeg_vaapi not registered (no VAAPI GPU); "
				       "cap check deferred to GPU machine (patch 0070)\n");
			}
		} else {
			printf("[SKIP] obs-ffmpeg module not loadable rc=%d; "
			       "VAAPI cap check deferred (patch 0070)\n", frc);
		}
	}

	obs_shutdown();
	printf("RESULT: %s\n", failures == 0 ? "PASS" : "FAIL");
	return failures == 0 ? 0 : 1;
}

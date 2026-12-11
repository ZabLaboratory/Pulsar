/* Iteration 5 (F1, Linux presentation): windowed EGL presentation
 * against the real fork libobs/libobs-opengl under Xvfb (llvmpipe).
 *
 * Creates a real X11 window, an obs_display on it, and counts draw
 * callbacks (each followed by eglSwapBuffers in device_present) over
 * a fixed window. Reads the fork's present diagnostics
 * (pulsar_opengl_program_present_snapshot, patch 0067) via dlsym and
 * checks present_calls tracks the draws.
 *
 * This proves the presentation *path* compiles, runs and presents
 * frames on software GL. It proves nothing about a real GPU, a real
 * compositor, vsync pacing or display latency -- that needs a Linux
 * machine with GPU + screen, and is not simulated here.
 *
 * Usage: program-present-linux-probe [seconds] [libobs-data-dir]
 * The data dir (rundir share/obs/libobs) is where the base effects
 * live; the headless binary finds it relative to itself, this probe
 * does not, so CMake passes it explicitly.
 * Exit 0 = all checks pass, 1 = failure, one line per check.
 */
#include <obs.h>
#include <graphics/graphics.h>

#include <X11/Xlib.h>
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

static int failures = 0;

static void check(const char *name, bool ok, const char *detail)
{
	printf("[%s] %s %s\n", ok ? "PASS" : "FAIL", name, detail ? detail : "");
	fflush(stdout);
	if (!ok)
		failures++;
}

static int64_t now_ns(void)
{
	struct timespec ts;
	clock_gettime(CLOCK_MONOTONIC, &ts);
	return (int64_t)ts.tv_sec * 1000000000LL + ts.tv_nsec;
}

#define MAX_DRAWS 65536
static int64_t draw_times[MAX_DRAWS];
static volatile uint64_t draw_count = 0;

static void draw(void *param, uint32_t cx, uint32_t cy)
{
	(void)param;
	(void)cx;
	(void)cy;
	uint64_t n = draw_count++;
	if (n < MAX_DRAWS)
		draw_times[n] = now_ns();
	obs_render_main_texture();
}

/* Mirror of libobs-opengl/pulsar-program-present-linux.h (patch 0067).
 * Kept local so the probe also builds against a fork without the
 * patch; the dlsym then simply reports it absent. */
struct present_snapshot {
	uint32_t version;
	int32_t swap_interval;
	uint64_t readiness_checks;
	uint64_t present_calls;
	int64_t last_present_begin_ns;
	int64_t last_present_end_ns;
	int64_t present_total_ns;
	int64_t present_max_ns;
};
typedef bool (*snapshot_fn)(struct present_snapshot *, size_t);

static int cmp_i64(const void *a, const void *b)
{
	int64_t x = *(const int64_t *)a, y = *(const int64_t *)b;
	return (x > y) - (x < y);
}

int main(int argc, char **argv)
{
	double seconds = argc > 1 ? atof(argv[1]) : 3.0;
	if (seconds <= 0)
		seconds = 3.0;
	char detail[512];

	Display *xdisplay = XOpenDisplay(NULL);
	check("XOpenDisplay", xdisplay != NULL, xdisplay ? "" : "no DISPLAY (run under Xvfb)");
	if (!xdisplay)
		return 1;
	Window window = XCreateSimpleWindow(xdisplay, DefaultRootWindow(xdisplay), 0, 0, 1280, 720, 0, 0, 0);
	XMapWindow(xdisplay, window);
	XFlush(xdisplay);
	snprintf(detail, sizeof(detail), "window=0x%lx 1280x720", (unsigned long)window);
	check("X11 window created+mapped", window != 0, detail);

	if (!obs_startup("en-US", NULL, NULL)) {
		check("obs_startup", false, "");
		return 1;
	}
	check("obs_startup", true, "");
	if (argc > 2)
		obs_add_data_path(argv[2]);

	struct obs_video_info ovi = {0};
	ovi.graphics_module = "libobs-opengl.so";
	ovi.fps_num = 60;
	ovi.fps_den = 1;
	ovi.base_width = 1280;
	ovi.base_height = 720;
	ovi.output_width = 1280;
	ovi.output_height = 720;
	ovi.output_format = VIDEO_FORMAT_NV12;
	ovi.colorspace = VIDEO_CS_DEFAULT;
	ovi.range = VIDEO_RANGE_DEFAULT;
	ovi.adapter = 0;
	ovi.gpu_conversion = true;
	ovi.scale_type = OBS_SCALE_BICUBIC;
	int rc = obs_reset_video(&ovi);
	snprintf(detail, sizeof(detail), "rc=%d 1280x720@60 libobs-opengl.so", rc);
	check("obs_reset_video (offscreen EGL pbuffer)", rc == OBS_VIDEO_SUCCESS, detail);
	if (rc != OBS_VIDEO_SUCCESS)
		return 1;

	struct gs_init_data init = {0};
	init.window.id = (uint32_t)window;
	init.window.display = xdisplay;
	init.cx = 1280;
	init.cy = 720;
	init.num_backbuffers = 1;
	init.format = GS_RGBA;
	init.zsformat = GS_ZS_NONE;
	init.adapter = 0;
	obs_display_t *display = obs_display_create(&init, 0xFF000000);
	check("obs_display_create (X11/EGL swapchain)", display != NULL, "");
	if (!display)
		return 1;
	obs_display_add_draw_callback(display, draw, NULL);

	int64_t start = now_ns();
	usleep((useconds_t)(seconds * 1000000.0));
	int64_t elapsed = now_ns() - start;
	uint64_t draws = draw_count;

	/* Snapshot while the display still exists, under graphics lock. */
	struct present_snapshot snap = {0};
	bool have_snap = false;
	void *handle = dlopen("libobs-opengl.so", RTLD_NOW | RTLD_NOLOAD);
	snapshot_fn fn = handle ? (snapshot_fn)dlsym(handle, "pulsar_opengl_program_present_snapshot") : NULL;
	if (fn) {
		obs_enter_graphics();
		have_snap = fn(&snap, sizeof(snap));
		obs_leave_graphics();
	}

	obs_display_remove_draw_callback(display, draw, NULL);
	obs_display_destroy(display);
	check("obs_display_destroy", true, "");

	double fps = (double)draws / ((double)elapsed / 1e9);
	snprintf(detail, sizeof(detail), "draws=%llu in %.2fs = %.1f fps (llvmpipe, video thread paced at 60)",
		 (unsigned long long)draws, (double)elapsed / 1e9, fps);
	check("frames presented > 0", draws > 0, detail);
	/* Video thread targets 60 fps; llvmpipe 720p should keep up, but
	 * only require a sane floor -- cadence on real hardware is a
	 * different measurement. */
	check("present cadence >= 30 fps (software GL floor)", fps >= 30.0, detail);

	if (draws > 2 && draws <= MAX_DRAWS) {
		static int64_t intervals[MAX_DRAWS];
		uint64_t n = draws - 1;
		for (uint64_t i = 0; i < n; i++)
			intervals[i] = draw_times[i + 1] - draw_times[i];
		qsort(intervals, n, sizeof(int64_t), cmp_i64);
		snprintf(detail, sizeof(detail), "draw interval ms: median=%.2f p95=%.2f max=%.2f",
			 intervals[n / 2] / 1e6, intervals[(n * 95) / 100] / 1e6, intervals[n - 1] / 1e6);
		check("draw interval stats", true, detail);
	}

	if (have_snap) {
		snprintf(detail, sizeof(detail),
			 "version=%u swap_interval=%d readiness=%llu present_calls=%llu "
			 "present mean=%.3fms max=%.3fms",
			 snap.version, snap.swap_interval, (unsigned long long)snap.readiness_checks,
			 (unsigned long long)snap.present_calls,
			 snap.present_calls ? (double)snap.present_total_ns / (double)snap.present_calls / 1e6 : 0.0,
			 (double)snap.present_max_ns / 1e6);
		check("present snapshot (patch 0067)", snap.version == 1 && snap.present_calls > 0, detail);
		/* present happens after the draw callback in the same video
		 * tick; allow the in-flight frame. */
		int64_t diff = (int64_t)snap.present_calls - (int64_t)draws;
		snprintf(detail, sizeof(detail), "present_calls-draws=%lld", (long long)diff);
		check("present_calls tracks draws", diff >= -1 && diff <= 1, detail);
		check("readiness_checks == present_calls (no EGL gate)",
		      snap.readiness_checks == snap.present_calls, detail);
	} else {
		check("present snapshot (patch 0067)", false, "symbol absent: fork built without patch 0067");
	}

	obs_shutdown();
	XDestroyWindow(xdisplay, window);
	XCloseDisplay(xdisplay);
	printf("RESULT: %s\n", failures ? "FAIL" : "PASS");
	return failures ? 1 : 0;
}

/******************************************************************************
 Copyright (C) 2014 by John R. Bradley <jrb@turrettech.com>
 Copyright (C) 2023 by Lain Bailey <lain@obsproject.com>

 This program is free software: you can redistribute it and/or modify
 it under the terms of the GNU General Public License as published by
 the Free Software Foundation, either version 2 of the License, or
 (at your option) any later version.

 This program is distributed in the hope that it will be useful,
 but WITHOUT ANY WARRANTY; without even the implied warranty of
 MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 GNU General Public License for more details.

 You should have received a copy of the GNU General Public License
 along with this program.  If not, see <http://www.gnu.org/licenses/>.
 ******************************************************************************/

#pragma once

#include <obs-module.h>

#include "cef-headers.hpp"
#include "browser-app.hpp"
#include "browser-source-task-state.hpp"
#include "browser-render-callback-gate.hpp"
#include "ready-texture-queue.hpp"
#include <atomic>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <string>
#include <mutex>
#include <memory>
#include <vector>

enum class ControlLevel : int {
	None,
	ReadObs,
	ReadUser,
	Basic,
	Advanced,
	All,
};

enum class BrowserSourceDestroyDisposition : int {
	QueueOnCefUi,
	DeleteNow,
	Fatal,
};

// Pulsar #158 / ADR Prism 028 §3.2 -- upstream obs-browser ships ReadObs here,
// which hands EVERY page loaded in a browser source `window.obsstudio.
// getStatus()` (streaming / recording / replay-buffer / virtual-cam state) for
// free, from inside our broadcast process. Pulsar loads third-party pages by
// design (partner overlays, sponsor widgets, Solar compositions built from
// authored scenes), and NOTHING in Zab reads `window.obsstudio` -- so the
// minimum useful level is None, and None is what an unpinned path must
// inherit. `None` still answers `getControlLevel` (browser-client.cpp), which
// is how a page discovers it is sandboxed instead of hanging on a callback.
//
// This default is the FLOOR, not the mechanism: every creation path Pulsar
// owns pins the key EXPLICITLY (scripts/check-webpage-control-level.py gates
// that). The default only covers paths with no creation call at all -- a scene
// collection loaded from disk carrying a browser source whose settings predate
// this change.
inline constexpr ControlLevel DEFAULT_CONTROL_LEVEL = ControlLevel::None;

extern bool hwaccel;

/*
 * CEF owns the actual browser lifetime, which is longer than the
 * BrowserSource object lifetime because CloseBrowser() is asynchronous.  The
 * plugin unload path uses these hooks to keep CefRunMessageLoop alive until
 * CEF has delivered OnBeforeClose for every browser it created.
 */
void BrowserSourceBeginShutdown();
void BrowserSourceCloseAllBrowsers();
std::size_t BrowserSourceLiveBrowserCount();
bool BrowserSourceShutdownComplete();
bool BrowserSourceMarkDrained();
bool BrowserSourceShutdownStarted();
/* Wait for the manager thread's successful CefInitialize, with a bound. */
bool BrowserSourceWaitForCefReady();
/* Non-blocking readiness state used by destruction/error paths. */
bool BrowserSourceCefReady();
/* Initialization failure is terminal for this plugin instance. */
bool BrowserSourceCefInitializationFailed();
bool BrowserSourceCanCreateBrowser();
void BrowserSourceDestroyTaskComplete();
void BrowserSourceBrowserCreated(CefRefPtr<CefBrowser> browser, BrowserSource *source);
void BrowserSourceBrowserClosed(int browser_id);
void BrowserSourceFinalizeBrowserClose(int browser_id);
std::vector<int> BrowserSourceBrowserIdsForSource(BrowserSource *source);
BrowserSourceDestroyDisposition BrowserSourcePrepareDestroy(BrowserSource *source,
									std::vector<int> *browser_ids);
void BrowserSourceEnqueueDestroyClose(int browser_id);
bool BrowserSourceRequestBrowserClose(int browser_id, CefRefPtr<CefBrowserHost> browser_host);

struct BrowserSource {
	BrowserSource **p_prev_next = nullptr;
	BrowserSource *next = nullptr;

	obs_source_t *source = nullptr;
	obs_weak_source_t *weak_source = nullptr;
	uint64_t source_generation = 0;

	bool tex_sharing_avail = false;
	std::atomic<bool> create_browser = false;
	std::recursive_mutex lockBrowser;
	CefRefPtr<CefBrowser> cefBrowser;

	std::string url;
	std::string css;
	gs_texture_t *texture = nullptr;
	gs_texture_t *extra_texture = nullptr;
	std::atomic<bool> vision_ready_texture_queue{false};
	int vision_capture_fps = 288;
	uint64_t vision_queue_feedback_ns = 0;
#if defined(_WIN32) && defined(ENABLE_BROWSER_SHARED_TEXTURE)
	ReadyTextureQueue ready_texture_queue;
#endif
	uint32_t last_cx = 0;
	uint32_t last_cy = 0;
	gs_color_format last_format = GS_UNKNOWN;

#ifdef ENABLE_BROWSER_SHARED_TEXTURE
#ifdef _WIN32
	void *last_handle = INVALID_HANDLE_VALUE;
#elif defined(__APPLE__)
	void *last_handle = nullptr;
#endif
#endif

	int width = 0;
	int height = 0;
	bool fps_custom = false;
	int fps = 0;
	double canvas_fps = 0;
	bool restart = false;
	bool shutdown_on_invisible = false;
	bool is_local = false;
	bool first_update = true;
	bool reroute_audio = true;
	std::atomic<bool> destroying = false;
	std::shared_ptr<BrowserRenderCallbackGate> render_callbacks;
	std::shared_ptr<BrowserSourceTaskState> task_state;
	ControlLevel webpage_control_level = DEFAULT_CONTROL_LEVEL;
#if defined(BROWSER_EXTERNAL_BEGIN_FRAME_ENABLED) && defined(ENABLE_BROWSER_SHARED_TEXTURE)
	bool reset_frame = false;
#endif
	bool is_showing = false;

	inline bool DestroyTextures(BrowserRenderCallbackGate::CallbackPause &callback_pause)
	{
		if (render_callbacks && !callback_pause)
			return false;
		obs_enter_graphics();
#if defined(_WIN32) && defined(ENABLE_BROWSER_SHARED_TEXTURE)
		ready_texture_queue.reset();
#endif
		if (extra_texture) {
			gs_texture_destroy(extra_texture);
			extra_texture = nullptr;
			last_cx = 0;
			last_cy = 0;
			last_format = GS_UNKNOWN;
		}
		if (texture) {
			gs_texture_destroy(texture);
			texture = nullptr;
		}
		obs_leave_graphics();
		return true;
	}

	inline bool DestroyTextures(bool render_callback_active = false)
	{
		BrowserRenderCallbackGate::CallbackPause callback_pause;
		if (render_callbacks) {
			if (render_callback_active)
				callback_pause = render_callbacks->try_pause_for_current_callback();
			else
				callback_pause = render_callbacks->pause_for_texture_destroy();
			if (!callback_pause)
				return false;
		}
		return DestroyTextures(callback_pause);
	}

	/* ---------------------------- */

	bool CreateBrowser();
	void DestroyBrowser();
	void UnlinkFromBrowserList();
	void ExecuteOnBrowser(BrowserFunc func, bool async = false);

	/* ---------------------------- */

	BrowserSource(obs_data_t *settings, obs_source_t *source);
	~BrowserSource();

	void Destroy();

	void Update(obs_data_t *settings = nullptr);
	void Tick();
	void Render();
	void UpdateExtraTexture();
	void SendTextureQueueState();
	std::string TextureQueueStateJson();
	bool UsesVisionTextureQueue() const
	{
#if defined(_WIN32) && defined(ENABLE_BROWSER_SHARED_TEXTURE)
		return vision_ready_texture_queue && hwaccel && tex_sharing_avail;
#else
		return false;
#endif
	}
#if defined(_WIN32) && defined(ENABLE_BROWSER_SHARED_TEXTURE)
	bool TryQueueSharedTexture(uint32_t handle);
#endif

	void SendMouseClick(const struct obs_mouse_event *event, int32_t type, bool mouse_up, uint32_t click_count);
	void SendMouseMove(const struct obs_mouse_event *event, bool mouse_leave);
	void SendMouseWheel(const struct obs_mouse_event *event, int x_delta, int y_delta);
	void SendFocus(bool focus);
	void SendKeyClick(const struct obs_key_event *event, bool key_up);
	void SetShowing(bool showing);
	void SetActive(bool active);
	void Refresh();

#if defined(BROWSER_EXTERNAL_BEGIN_FRAME_ENABLED) && defined(ENABLE_BROWSER_SHARED_TEXTURE)
	inline void SignalBeginFrame();
#endif

	void SetBrowser(CefRefPtr<CefBrowser> b);
	CefRefPtr<CefBrowser> GetBrowser();
	void DetachBrowser(int browser_id);
	obs_source_t *GetStrongSource();
};

// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#if defined(_WIN32) && defined(ENABLE_BROWSER_SHARED_TEXTURE)
#include "ready-texture-order.hpp"
#include <obs-module.h>
#include <util/platform.h>
#include <d3d11.h>
#include <wrl/client.h>
#include <utility>

// All methods, including destruction, run under obs_enter_graphics (Render
// already owns that lock). No worker touches OBS's immediate context. The CEF
// resource is copied inside its callback, never retained across the callback.
class ReadyTextureQueue {
public:
	enum class Admission { accepted, full, unavailable };
	struct Stats {
		uint64_t received = 0, admitted = 0, published = 0, repeated = 0;
		uint64_t full = 0, abandoned = 0, failures = 0;
		uint64_t ordinal = 0, ready_ns = 0, publication_ns = 0, arrival_ns = 0;
		size_t pending = 0, ready = 0;
		bool active = false;
	};

	~ReadyTextureQueue() { reset(); }
	void reset()
	{
		stats_.abandoned += order_.count();
		order_.clear();
		for (auto &slot : slots_) {
			if (slot.texture)
				gs_texture_destroy(slot.texture);
			slot.texture = nullptr;
			slot.query.Reset();
		}
		context_.Reset();
		device_.Reset();
		width_ = height_ = 0;
		format_ = GS_UNKNOWN;
		last_frame_ = 0;
		failed_ = false;
		stats_.active = false;
	}
	Admission admit(gs_texture_t *source, uint64_t now)
	{
		++stats_.received;
		const auto width = gs_texture_get_width(source);
		const auto height = gs_texture_get_height(source);
		const auto format = gs_texture_get_color_format(source);
		if (failed_)
			return Admission::unavailable;
		if (width != width_ || height != height_ || format != format_) {
			reset();
			if (!initialize(width, height, format)) {
				reset();
				failed_ = true;
				++stats_.failures;
				blog(LOG_WARNING, "[pulsar-browser] Vision ready queue unavailable; using ordinary texture copy");
				return Admission::unavailable;
			}
		}
		poll(now);
		if (failed_)
			return Admission::unavailable;
		if (order_.full()) {
			++stats_.full;
			return Admission::full;
		}
		auto &slot = slots_[order_.tail()];
		gs_copy_texture(slot.texture, source);
		context_->End(slot.query.Get());
		context_->Flush();
		order_.push(stats_.received, now);
		++stats_.admitted;
		return Admission::accepted;
	}
	bool publish(gs_texture_t *&output, uint64_t frame, uint64_t now)
	{
		if (!context_ || failed_ || frame == last_frame_)
			return false;
		last_frame_ = frame;
		poll(now);
		if (failed_)
			return false;
		if (!order_.can_publish(now)) {
			if (output)
				++stats_.repeated;
			return false;
		}
		auto &slot = slots_[order_.head()];
		if (output && (gs_texture_get_width(output) != width_ || gs_texture_get_height(output) != height_ ||
			       gs_texture_get_color_format(output) != format_)) {
			gs_texture_destroy(output);
			output = nullptr;
		}
		// Existing output returns to the pool. Commands sampling it were issued
		// earlier on this same immediate context; reuse cannot overtake them.
		std::swap(slot.texture, output);
		if (!slot.texture)
			slot.texture = gs_texture_create(width_, height_, format_, 1, nullptr, 0);
		if (!slot.texture) {
			failed_ = true;
			stats_.active = false;
			++stats_.failures;
		}
		const auto entry = order_.pop();
		++stats_.published;
		stats_.ordinal = entry.ordinal;
		stats_.arrival_ns = entry.arrival_ns;
		stats_.ready_ns = entry.ready_ns;
		stats_.publication_ns = os_gettime_ns();
		return true;
	}
	Stats stats(uint64_t now)
	{
		poll(now);
		auto result = stats_;
		result.pending = order_.count();
		result.ready = order_.ready();
		return result;
	}

private:
	struct Slot {
		gs_texture_t *texture = nullptr;
		Microsoft::WRL::ComPtr<ID3D11Query> query;
	};
	std::array<Slot, ReadyTextureOrder::capacity> slots_{};
	Microsoft::WRL::ComPtr<ID3D11Device> device_;
	Microsoft::WRL::ComPtr<ID3D11DeviceContext> context_;
	ReadyTextureOrder order_;
	Stats stats_;
	uint32_t width_ = 0, height_ = 0;
	gs_color_format format_ = GS_UNKNOWN;
	uint64_t last_frame_ = 0;
	bool failed_ = false;
	bool initialize(uint32_t width, uint32_t height, gs_color_format format)
	{
		// Eight pending plus one displayed 4-byte texture, at most128MiB.
		if (gs_get_device_type() != GS_DEVICE_DIRECT3D_11 || !width || !height ||
		    uint64_t(width) * height * 4 * (ReadyTextureOrder::capacity + 1) > 128 * 1024 * 1024 ||
		    (format != GS_BGRA && format != GS_BGRA_UNORM && format != GS_RGBA && format != GS_RGBA_UNORM))
			return false;
		device_ = static_cast<ID3D11Device *>(gs_get_device_obj());
		if (!device_)
			return false;
		device_->GetImmediateContext(context_.GetAddressOf());
		const D3D11_QUERY_DESC query_desc{D3D11_QUERY_EVENT, 0};
		for (auto &slot : slots_) {
			slot.texture = gs_texture_create(width, height, format, 1, nullptr, 0);
			if (!slot.texture || FAILED(device_->CreateQuery(&query_desc, slot.query.GetAddressOf())))
				return false;
		}
		width_ = width;
		height_ = height;
		format_ = format;
		stats_.active = true;
		return true;
	}
	void poll(uint64_t /*now*/)
	{
		if (!context_ || failed_)
			return;
		for (size_t i = order_.ready(); i < order_.count(); ++i) {
			const size_t index = (order_.head() + i) % ReadyTextureOrder::capacity;
			BOOL complete = FALSE;
			const auto result = context_->GetData(slots_[index].query.Get(), &complete, sizeof(complete),
						     D3D11_ASYNC_GETDATA_DONOTFLUSH);
			if (FAILED(result)) {
				failed_ = true;
				stats_.active = false;
				++stats_.failures;
				blog(LOG_WARNING, "[pulsar-browser] Vision ready queue GPU query failed: 0x%08lx", result);
				break;
			}
			if (result != S_OK || !complete)
				break;
			// Timestamp after successful GetData, never before the readiness check.
			order_.complete(index, os_gettime_ns());
		}
	}
};
#endif

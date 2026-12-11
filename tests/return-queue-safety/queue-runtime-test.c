#ifdef _WIN32
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include "shared-memory-queue.h"
#include "tiny-nv12-scale.h"

#define PULSAR_CHECK(expr)                                                         \
	do {                                                                         \
		if (!(expr)) {                                                        \
			fprintf(stderr, "CHECK FAILED: %s (%s:%d)\n", #expr, __FILE__, \
				__LINE__);                                              \
			abort();                                                       \
		}                                                                    \
	} while (0)

#define SIZE (64 * 64 * 3 / 2)
static video_queue_t *writer;
static HANDLE producer_done;

static void publish(uint64_t frame)
{
    uint8_t pixels[SIZE];
    memset(pixels, (int)(frame % 251), sizeof(pixels));
    uint8_t *planes[] = {pixels, pixels + 64 * 64};
    uint32_t stride[] = {64, 64};
    struct video_queue_frame_metadata metadata = {0};
    metadata.frame_id = frame;
    metadata.pts_ns = frame * 16666667;
    metadata.valid = 1;
    PULSAR_CHECK(video_queue_write_ex(writer, planes, stride, metadata.pts_ns,
                               VIDEO_QUEUE_PIXEL_FORMAT_NV12, &metadata));
}

static DWORD WINAPI produce(void *unused)
{
    (void)unused;
    for (uint64_t frame = 2; frame <= 1000; ++frame) {
        publish(frame);
        Sleep(1);
    }
    SetEvent(producer_done);
    return 0;
}

int main(void)
{
    wchar_t name[100];
    swprintf(name, 100, L"Local\\Pulsar253Test-ProgramReturnVideo-%lu", GetCurrentProcessId());
    writer = video_queue_create_named(64, 64, 166667, name);
    PULSAR_CHECK(writer);
    video_queue_t *reader = video_queue_open_named(name);
    PULSAR_CHECK(reader);
    PULSAR_CHECK(!video_queue_has_unread_frame(NULL));
    PULSAR_CHECK(!video_queue_has_unread_frame(reader));
    publish(1);
    PULSAR_CHECK(video_queue_state(reader) == SHARED_QUEUE_STATE_READY);
    PULSAR_CHECK(video_queue_has_unread_frame(reader));
    nv12_scale_t scaler = {0};
    nv12_scale_init(&scaler, TARGET_FORMAT_NV12, 64, 64, 64, 64);
    uint8_t output[SIZE];
    uint64_t pts = 0;
    struct video_queue_frame_metadata metadata = {0};
    PULSAR_CHECK(video_queue_read_ex(reader, &scaler, output, &pts, &metadata));
    PULSAR_CHECK(metadata.frame_id == 1 && pts == 16666667);
    PULSAR_CHECK(!video_queue_has_unread_frame(reader));
    producer_done = CreateEventW(NULL, TRUE, FALSE, NULL);
    PULSAR_CHECK(producer_done);
    HANDLE thread = CreateThread(NULL, 0, produce, NULL, 0, NULL);
    PULSAR_CHECK(thread);
    uint64_t last = 1;
    unsigned samples = 0;
    /* Sleep(1) may use a 15.6ms quantum in an ordinary Windows process. */
    DWORD deadline = GetTickCount() + 25000;
    while (WaitForSingleObject(producer_done, 0) != WAIT_OBJECT_0 || video_queue_has_unread_frame(reader)) {
        PULSAR_CHECK((LONG)(deadline - GetTickCount()) > 0);
        if (video_queue_has_unread_frame(reader) && video_queue_read_ex(reader, &scaler, output, &pts, &metadata)) {
            PULSAR_CHECK(metadata.frame_id > last);
            PULSAR_CHECK(pts == metadata.frame_id * 16666667);
            for (unsigned i = 0; i < SIZE; ++i)
                PULSAR_CHECK(output[i] == (uint8_t)(metadata.frame_id % 251));
            last = metadata.frame_id;
            ++samples;
        } else {
            Sleep(0);
        }
    }
    PULSAR_CHECK(WaitForSingleObject(thread, 1000) == WAIT_OBJECT_0);
    PULSAR_CHECK(last == 1000 && samples > 0);
    PULSAR_CHECK(!video_queue_has_unread_frame(reader));
    video_queue_close(writer);
    PULSAR_CHECK(!video_queue_has_unread_frame(reader));
    video_queue_close(reader);
    CloseHandle(thread);
    CloseHandle(producer_done);
    printf("PASS: readiness, read-only reader, stop, and %u coherent concurrent publications\n", samples);
    return 0;
}
#else /* POSIX (Linux socle B3) */
#define _POSIX_C_SOURCE 200809L
#include <pthread.h>
#include <sched.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include "shared-memory-queue.h"
#include "tiny-nv12-scale.h"

#define PULSAR_CHECK(expr)                                                         \
	do {                                                                         \
		if (!(expr)) {                                                        \
			fprintf(stderr, "CHECK FAILED: %s (%s:%d)\n", #expr, __FILE__, \
				__LINE__);                                              \
			abort();                                                       \
		}                                                                    \
	} while (0)

#define SIZE (64 * 64 * 3 / 2)
static video_queue_t *writer;
static volatile int producer_done;

static void publish(uint64_t frame)
{
    uint8_t pixels[SIZE];
    memset(pixels, (int)(frame % 251), sizeof(pixels));
    uint8_t *planes[] = {pixels, pixels + 64 * 64};
    uint32_t stride[] = {64, 64};
    struct video_queue_frame_metadata metadata = {0};
    metadata.frame_id = frame;
    metadata.pts_ns = frame * 16666667;
    metadata.valid = 1;
    PULSAR_CHECK(video_queue_write_ex(writer, planes, stride, metadata.pts_ns,
                               VIDEO_QUEUE_PIXEL_FORMAT_NV12, &metadata));
}

static void *produce(void *unused)
{
    (void)unused;
    for (uint64_t frame = 2; frame <= 1000; ++frame) {
        publish(frame);
        struct timespec ts = {0, 1000000};
        nanosleep(&ts, NULL);
    }
    __atomic_store_n(&producer_done, 1, __ATOMIC_RELEASE);
    return NULL;
}

static uint64_t monotonic_ms(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000 + (uint64_t)ts.tv_nsec / 1000000;
}

int main(void)
{
    wchar_t name[100];
    swprintf(name, 100, L"Local\\Pulsar253Test-ProgramReturnVideo-%ld", (long)getpid());
    writer = video_queue_create_named(64, 64, 166667, name);
    PULSAR_CHECK(writer);
    /* A second writer on the same name must fail (exclusion token). */
    PULSAR_CHECK(!video_queue_create_named(64, 64, 166667, name));
    video_queue_t *reader = video_queue_open_named(name);
    PULSAR_CHECK(reader);
    PULSAR_CHECK(!video_queue_has_unread_frame(NULL));
    PULSAR_CHECK(!video_queue_has_unread_frame(reader));
    publish(1);
    PULSAR_CHECK(video_queue_state(reader) == SHARED_QUEUE_STATE_READY);
    PULSAR_CHECK(video_queue_has_unread_frame(reader));
    nv12_scale_t scaler = {0};
    nv12_scale_init(&scaler, TARGET_FORMAT_NV12, 64, 64, 64, 64);
    uint8_t output[SIZE];
    uint64_t pts = 0;
    struct video_queue_frame_metadata metadata = {0};
    PULSAR_CHECK(video_queue_read_ex(reader, &scaler, output, &pts, &metadata));
    PULSAR_CHECK(metadata.frame_id == 1 && pts == 16666667);
    PULSAR_CHECK(!video_queue_has_unread_frame(reader));
    pthread_t thread;
    PULSAR_CHECK(pthread_create(&thread, NULL, produce, NULL) == 0);
    uint64_t last = 1;
    unsigned samples = 0;
    uint64_t deadline = monotonic_ms() + 25000;
    while (!__atomic_load_n(&producer_done, __ATOMIC_ACQUIRE) || video_queue_has_unread_frame(reader)) {
        PULSAR_CHECK(monotonic_ms() < deadline);
        if (video_queue_has_unread_frame(reader) && video_queue_read_ex(reader, &scaler, output, &pts, &metadata)) {
            PULSAR_CHECK(metadata.frame_id > last);
            PULSAR_CHECK(pts == metadata.frame_id * 16666667);
            for (unsigned i = 0; i < SIZE; ++i)
                PULSAR_CHECK(output[i] == (uint8_t)(metadata.frame_id % 251));
            last = metadata.frame_id;
            ++samples;
        } else {
            sched_yield();
        }
    }
    PULSAR_CHECK(pthread_join(thread, NULL) == 0);
    PULSAR_CHECK(last == 1000 && samples > 0);
    PULSAR_CHECK(!video_queue_has_unread_frame(reader));
    struct video_queue_read_counters counters = {0};
    video_queue_get_read_counters(reader, &counters);
    PULSAR_CHECK(counters.torn_count == 0);
    video_queue_close(writer);
    PULSAR_CHECK(!video_queue_has_unread_frame(reader));
    video_queue_close(reader);
    printf("PASS: readiness, read-only reader, stop, and %u coherent concurrent publications (gap=%llu dup=%llu retry=%llu torn=%llu)\n",
           samples, (unsigned long long)counters.gap_count,
           (unsigned long long)counters.duplicate_count,
           (unsigned long long)counters.retry_count,
           (unsigned long long)counters.torn_count);
    return 0;
}
#endif

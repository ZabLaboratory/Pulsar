/* Orphan cleanup proof for the POSIX shared-memory-queue backend
 * (patch 0069, Linux socle continuation chantier 3).
 *
 * Scenarios, each with its own queue name (pid-suffixed):
 *   1. writer child killed with SIGKILL after publishing a frame:
 *      shm + semaphore orphans remain, then a fresh
 *      video_queue_create_named() on the same name must reclaim
 *      them, publish, and close leaving /dev/shm clean;
 *   2. live writer: a second create on the same name must fail
 *      (never steal), and sweep must leave it alone;
 *   3. semaphore-only orphan (sem created, no shm): create must
 *      succeed by unlinking the stale semaphore;
 *   4. explicit video_queue_sweep_orphans() after SIGKILL removes
 *      the pair without recreating the queue.
 *
 * Linux only.  Exit 0 = all checks pass.
 */
#define _POSIX_C_SOURCE 200809L
#include <dirent.h>
#include <fcntl.h>
#include <semaphore.h>
#include <signal.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <unistd.h>
#include <wchar.h>

#include "shared-memory-queue.h"

static int failures = 0;

static void check(const char *name, bool ok, const char *detail)
{
	printf("[%s] %s %s\n", ok ? "PASS" : "FAIL", name, detail ? detail : "");
	fflush(stdout);
	if (!ok)
		failures++;
}

/* Count /dev/shm entries for one queue base name (shm + sem file). */
static int shm_entries(const char *base)
{
	DIR *dir = opendir("/dev/shm");
	if (!dir)
		return -1;
	int count = 0;
	struct dirent *entry;
	while ((entry = readdir(dir)) != NULL) {
		if (strstr(entry->d_name, base))
			count++;
	}
	closedir(dir);
	return count;
}

static void make_names(const char *tag, wchar_t *wname, size_t wcap, char *base, size_t bcap)
{
	snprintf(base, bcap, "OrphanTest-%s-%ld", tag, (long)getpid());
	swprintf(wname, wcap, L"Local\\%hs", base);
}

static bool publish_one(video_queue_t *vq)
{
	static uint8_t y[64 * 64];
	static uint8_t uv[64 * 32];
	memset(y, 0x42, sizeof(y));
	memset(uv, 0x80, sizeof(uv));
	uint8_t *data[2] = {y, uv};
	uint32_t linesize[2] = {64, 64};
	struct video_queue_frame_metadata meta = {0};
	meta.frame_id = 7;
	meta.valid = 1;
	return video_queue_write_ex(vq, data, linesize, 123,
				    VIDEO_QUEUE_PIXEL_FORMAT_NV12, &meta);
}

/* Child: create the queue, publish, signal readiness via pipe, then
 * wait to be killed.  Never returns. */
static void writer_child(const wchar_t *wname, int ready_fd)
{
	video_queue_t *vq = video_queue_create_named(64, 64, 16666667, wname);
	if (!vq || !publish_one(vq))
		_exit(3);
	char c = 'R';
	if (write(ready_fd, &c, 1) != 1)
		_exit(4);
	for (;;)
		pause();
}

static pid_t spawn_writer(const wchar_t *wname)
{
	int pipefd[2];
	if (pipe(pipefd) != 0)
		return -1;
	pid_t pid = fork();
	if (pid == 0) {
		close(pipefd[0]);
		writer_child(wname, pipefd[1]);
	}
	close(pipefd[1]);
	char c = 0;
	ssize_t n = read(pipefd[0], &c, 1);
	close(pipefd[0]);
	if (n != 1 || c != 'R') {
		kill(pid, SIGKILL);
		waitpid(pid, NULL, 0);
		return -1;
	}
	return pid;
}

int main(void)
{
	char detail[256];

	/* 1. SIGKILLed writer -> reclaim on next create. */
	{
		wchar_t wname[128];
		char base[96];
		make_names("kill", wname, 128, base, sizeof(base));
		pid_t pid = spawn_writer(wname);
		check("spawn writer (kill case)", pid > 0, base);
		if (pid > 0) {
			kill(pid, SIGKILL);
			waitpid(pid, NULL, 0);
			int orphans = shm_entries(base);
			snprintf(detail, sizeof(detail), "entries=%d after SIGKILL", orphans);
			check("orphans remain after SIGKILL", orphans == 2, detail);

			video_queue_t *vq =
				video_queue_create_named(64, 64, 16666667, wname);
			check("create reclaims orphaned queue", vq != NULL, "");
			if (vq) {
				check("reclaimed queue publishes", publish_one(vq), "");
				video_queue_t *reader = video_queue_open_named(wname);
				check("reader opens reclaimed queue", reader != NULL, "");
				if (reader)
					video_queue_close(reader);
				video_queue_close(vq);
			}
			snprintf(detail, sizeof(detail), "entries=%d after close",
				 shm_entries(base));
			check("no orphan left after reclaim+close",
			      shm_entries(base) == 0, detail);
		}
	}

	/* 2. Live writer is never stolen, sweep leaves it alone. */
	{
		wchar_t wname[128];
		char base[96];
		make_names("live", wname, 128, base, sizeof(base));
		pid_t pid = spawn_writer(wname);
		check("spawn writer (live case)", pid > 0, base);
		if (pid > 0) {
			video_queue_t *second =
				video_queue_create_named(64, 64, 16666667, wname);
			check("second create refused while writer live",
			      second == NULL, "");
			if (second)
				video_queue_close(second);
			int swept = video_queue_sweep_orphans();
			snprintf(detail, sizeof(detail), "swept=%d entries=%d", swept,
				 shm_entries(base));
			check("sweep leaves live queue alone",
			      shm_entries(base) == 2, detail);
			kill(pid, SIGKILL);
			waitpid(pid, NULL, 0);
			video_queue_sweep_orphans();
			check("cleanup after live case", shm_entries(base) == 0, "");
		}
	}

	/* 3. Semaphore-only orphan. */
	{
		wchar_t wname[128];
		char base[96];
		make_names("semonly", wname, 128, base, sizeof(base));
		char sem_name[160];
		/* Mirror queue_posix_names(): "Local\X" -> pulsar-smq-Local_X */
		snprintf(sem_name, sizeof(sem_name), "/pulsar-smq-Local_%s.sem", base);
		sem_t *sem = sem_open(sem_name, O_CREAT | O_EXCL, 0600, 1);
		check("plant semaphore-only orphan", sem != SEM_FAILED, sem_name);
		if (sem != SEM_FAILED)
			sem_close(sem);
		video_queue_t *vq = video_queue_create_named(64, 64, 16666667, wname);
		check("create succeeds past semaphore orphan", vq != NULL, "");
		if (vq) {
			check("queue publishes (sem-only case)", publish_one(vq), "");
			video_queue_close(vq);
		}
		check("no orphan left (sem-only case)", shm_entries(base) == 0, "");
	}

	/* 4. Explicit sweep after SIGKILL, no recreate. */
	{
		wchar_t wname[128];
		char base[96];
		make_names("sweep", wname, 128, base, sizeof(base));
		pid_t pid = spawn_writer(wname);
		check("spawn writer (sweep case)", pid > 0, base);
		if (pid > 0) {
			kill(pid, SIGKILL);
			waitpid(pid, NULL, 0);
			int swept = video_queue_sweep_orphans();
			snprintf(detail, sizeof(detail), "swept=%d entries=%d", swept,
				 shm_entries(base));
			check("explicit sweep removes orphan pair",
			      swept >= 1 && shm_entries(base) == 0, detail);
		}
	}

	printf("RESULT: %s\n", failures == 0 ? "PASS" : "FAIL");
	return failures == 0 ? 0 : 1;
}

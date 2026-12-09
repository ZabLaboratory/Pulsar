/* Harnais local du patch 62 (fichier 0065) - logique non-GPU.
 *
 * Compile et execute sur la VM Linux (gcc, C11, pthreads) :
 *   gcc -std=c11 -Wall -Wextra -O2 -pthread patch62-harness.c -o patch62-harness
 *   ./patch62-harness
 *
 * Ce que le harnais prouve (et ne prouve pas) :
 *   - PROUVE : la semantique des fragments repris octet-pour-octet du
 *     patch (setters x264/NVENC, consommations x264/NVENC, dispatch
 *     NULL->false) : consommation unique, coalescence des requetes,
 *     non-consommation au flush x264, pas de dechirement sous
 *     concurrence setter/consommateur.
 *   - NE PROUVE PAS : la compilation MSVC du fork, la valeur numerique
 *     de NV_ENC_PIC_FLAG_FORCEIDR (elle vient de nvEncodeAPI.h du SDK
 *     vendu par le fork, a confirmer au build Windows), le comportement
 *     reel de x264/NVENC face au flag, ni l'alignement IDR/Take en live.
 *     Voir PATCH62-AVANCEMENT-2026-12-09.md.
 *
 * Les deux setters ci-dessous sont octet-identiques aux fragments du
 * patch (verifie par check_patch62.py, P20). Les champs request_keyframe
 * sont declares _Atomic ici (le patch utilise `volatile bool` + os_atomic_*,
 * l'idiome libobs ; la semantique observable est la meme, les fonctions
 * testees ne mentionnent pas le qualifieur).
 */
#include <assert.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <pthread.h>

/* --- os_atomic_* minimal, meme semantique que util/threading-{windows,posix}.h --- */
static inline bool os_atomic_set_bool(_Atomic bool *ptr, bool val)
{
	return atomic_exchange(ptr, val);
}

static inline bool os_atomic_load_bool(const _Atomic bool *ptr)
{
	return atomic_load(ptr);
}

/* --- NVENC : valeur reelle dans nvEncodeAPI.h du SDK ; ici seule la semantique OU compte --- */
#define NV_ENC_PIC_FLAG_FORCEIDR 0x2u

/* --- structs minimales (champs utilises par les fragments) --- */
struct obs_x264 {
	_Atomic bool request_keyframe;
};

struct nvenc_data {
	_Atomic bool request_keyframe;
};

struct fake_pic {
	int b_keyframe;
};

struct fake_nvenc_params {
	uint32_t encodePicFlags;
};

/* --- FRAGMENTS REPRIS OCTET-POUR-OCTET DU PATCH (P20) --- */
static bool obs_x264_request_keyframe(void *data)
{
	struct obs_x264 *obsx264 = data;
	os_atomic_set_bool(&obsx264->request_keyframe, true);
	return true;
}

static bool nvenc_request_keyframe(void *data)
{
	struct nvenc_data *enc = data;
	os_atomic_set_bool(&enc->request_keyframe, true);
	return true;
}

/* --- consommations (memes lignes que le patch, adaptees aux structs minimales) --- */
static void x264_encode_sim(struct obs_x264 *obsx264, int has_frame, struct fake_pic *pic)
{
	if (has_frame && os_atomic_load_bool(&obsx264->request_keyframe)) {
		os_atomic_set_bool(&obsx264->request_keyframe, false);
		pic->b_keyframe = 1;
	}
}

static void nvenc_encode_base_sim(struct nvenc_data *enc, struct fake_nvenc_params *params)
{
	if (os_atomic_load_bool(&enc->request_keyframe)) {
		os_atomic_set_bool(&enc->request_keyframe, false);
		params->encodePicFlags |= NV_ENC_PIC_FLAG_FORCEIDR;
	}
}

/* --- dispatch libobs minimal (miroir de P03 : NULL -> false) --- */
struct fake_encoder_info {
	bool (*request_keyframe)(void *data);
};

struct fake_encoder {
	struct fake_encoder_info info;
	void *data;
};

static bool fake_obs_encoder_request_keyframe(struct fake_encoder *encoder)
{
	if (!encoder)
		return false;
	if (!encoder->info.request_keyframe)
		return false;
	return encoder->info.request_keyframe(encoder->data);
}

/* --- resultats --- */
static int failures = 0;

#define CHECK(cond, ...) do { \
	if (cond) { printf("PASS %s\n", __func__); } \
	else { printf("FAIL %s: ", __func__); printf(__VA_ARGS__); printf("\n"); failures++; } \
} while (0)

static void test_dispatch_null_callback(void)
{
	struct fake_encoder enc = {0}; /* info.request_keyframe == NULL : QSV/AMF v1 */
	CHECK(fake_obs_encoder_request_keyframe(&enc) == false,
	       "dispatch NULL callback doit retourner false");
}

static void test_dispatch_null_encoder(void)
{
	CHECK(fake_obs_encoder_request_keyframe(NULL) == false,
	       "dispatch NULL encoder doit retourner false");
}

static void test_dispatch_forwards(void)
{
	struct obs_x264 x = {0};
	struct fake_encoder enc = {0};
	enc.info.request_keyframe = obs_x264_request_keyframe;
	enc.data = &x;
	CHECK(fake_obs_encoder_request_keyframe(&enc) == true &&
	       os_atomic_load_bool(&x.request_keyframe) == true,
	       "dispatch doit appeler le callback et poser le drapeau");
}

static void test_x264_consume_once(void)
{
	struct obs_x264 x = {0};
	struct fake_pic pic = {0};
	obs_x264_request_keyframe(&x);
	x264_encode_sim(&x, 1, &pic);
	bool first_idr = pic.b_keyframe == 1;
	bool cleared = os_atomic_load_bool(&x.request_keyframe) == false;
	pic.b_keyframe = 0;
	x264_encode_sim(&x, 1, &pic);
	CHECK(first_idr && cleared && pic.b_keyframe == 0,
	       "IDR une seule fois puis drapeau efface (first=%d cleared=%d second=%d)",
	       first_idr, cleared, pic.b_keyframe);
}

static void test_x264_flush_does_not_consume(void)
{
	struct obs_x264 x = {0};
	struct fake_pic pic = {0};
	obs_x264_request_keyframe(&x);
	x264_encode_sim(&x, 0, &pic); /* frame == NULL : flush */
	bool still_set = os_atomic_load_bool(&x.request_keyframe) == true;
	x264_encode_sim(&x, 1, &pic);
	CHECK(still_set && pic.b_keyframe == 1,
	       "le flush ne doit pas consommer le drapeau (still=%d idr=%d)",
	       still_set, pic.b_keyframe);
}

static void test_x264_no_request_no_idr(void)
{
	struct obs_x264 x = {0};
	struct fake_pic pic = {0};
	x264_encode_sim(&x, 1, &pic);
	CHECK(pic.b_keyframe == 0, "sans requete, pas d'IDR");
}

static void test_x264_double_request_coalesces(void)
{
	struct obs_x264 x = {0};
	struct fake_pic pic = {0};
	obs_x264_request_keyframe(&x);
	obs_x264_request_keyframe(&x); /* deux Takes avant le prochain encode */
	x264_encode_sim(&x, 1, &pic);
	bool first_idr = pic.b_keyframe == 1;
	pic.b_keyframe = 0;
	x264_encode_sim(&x, 1, &pic);
	CHECK(first_idr && pic.b_keyframe == 0,
	       "deux requetes avant un encode = une seule IDR");
}

static void test_nvenc_consume_once(void)
{
	struct nvenc_data e = {0};
	struct fake_nvenc_params p = {0};
	nvenc_request_keyframe(&e);
	nvenc_encode_base_sim(&e, &p);
	bool first_idr = (p.encodePicFlags & NV_ENC_PIC_FLAG_FORCEIDR) != 0;
	bool cleared = os_atomic_load_bool(&e.request_keyframe) == false;
	p.encodePicFlags = 0;
	nvenc_encode_base_sim(&e, &p);
	CHECK(first_idr && cleared && p.encodePicFlags == 0,
	       "FORCEIDR une seule fois puis drapeau efface");
}

static void test_nvenc_flag_or_preserves_other_bits(void)
{
	struct nvenc_data e = {0};
	struct fake_nvenc_params p = {0};
	p.encodePicFlags = 0x8u; /* autre flag pre-existant (ex: EOS) */
	nvenc_request_keyframe(&e);
	nvenc_encode_base_sim(&e, &p);
	CHECK(p.encodePicFlags == (0x8u | NV_ENC_PIC_FLAG_FORCEIDR),
	       "le OU doit preserver les autres flags (got 0x%x)", p.encodePicFlags);
}

static void test_nvenc_no_request_no_flag(void)
{
	struct nvenc_data e = {0};
	struct fake_nvenc_params p = {0};
	nvenc_encode_base_sim(&e, &p);
	CHECK(p.encodePicFlags == 0, "sans requete, encodePicFlags reste 0");
}

/* --- concurrence : setter (Take) vs consommateur (encodeur) --- */
struct stress_ctx {
	struct obs_x264 x;
	_Atomic long sets;
	_Atomic long idrs;
	_Atomic bool stop;
};

static void *setter_thread(void *arg)
{
	struct stress_ctx *ctx = arg;
	for (long i = 0; i < 200000; i++) {
		obs_x264_request_keyframe(&ctx->x);
		atomic_fetch_add(&ctx->sets, 1);
	}
	return NULL;
}

static void *consumer_thread(void *arg)
{
	struct stress_ctx *ctx = arg;
	struct fake_pic pic = {0};
	while (!atomic_load(&ctx->stop)) {
		pic.b_keyframe = 0;
		x264_encode_sim(&ctx->x, 1, &pic);
		if (pic.b_keyframe == 1)
			atomic_fetch_add(&ctx->idrs, 1);
	}
	return NULL;
}

static void test_concurrent_set_consume(void)
{
	struct stress_ctx ctx;
	memset(&ctx, 0, sizeof(ctx));
	pthread_t setter, consumer;
	pthread_create(&consumer, NULL, consumer_thread, &ctx);
	pthread_create(&setter, NULL, setter_thread, &ctx);
	pthread_join(setter, NULL);
	/* drain : laisser le consommateur vider le dernier drapeau */
	for (int i = 0; i < 1000; i++) {
		struct fake_pic pic = {0};
		x264_encode_sim(&ctx.x, 1, &pic);
		if (pic.b_keyframe == 1)
			atomic_fetch_add(&ctx.idrs, 1);
	}
	atomic_store(&ctx.stop, true);
	pthread_join(consumer, NULL);
	long sets = atomic_load(&ctx.sets);
	long idrs = atomic_load(&ctx.idrs);
	bool drained = os_atomic_load_bool(&ctx.x.request_keyframe) == false;
	/* Chaque IDR consomme au moins un set ; chaque set donne au plus une IDR.
	 * Aucun crash, aucun drapeau reste en fin de drain. */
	CHECK(sets == 200000 && idrs >= 1 && idrs <= sets && drained,
	       "sets=%ld idrs=%ld drained=%d (attendu sets=200000, 1<=idrs<=sets, drained=1)",
	       sets, idrs, drained);
}

int main(void)
{
	test_dispatch_null_callback();
	test_dispatch_null_encoder();
	test_dispatch_forwards();
	test_x264_consume_once();
	test_x264_flush_does_not_consume();
	test_x264_no_request_no_idr();
	test_x264_double_request_coalesces();
	test_nvenc_consume_once();
	test_nvenc_flag_or_preserves_other_bits();
	test_nvenc_no_request_no_flag();
	test_concurrent_set_consume();
	printf("\n%s: %d echec(s)\n", failures == 0 ? "ALL CHECKS PASSED" : "FAILURES", failures);
	return failures == 0 ? 0 : 1;
}

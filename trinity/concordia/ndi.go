package main

import (
	"context"
	"errors"
	"fmt"
	"github.com/ebitengine/purego"
	"math"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"
	"unsafe"
)

var ndiSlug = regexp.MustCompile("[^A-Za-z0-9]+")

func ndiName(name string) string {
	name = strings.TrimSpace(name)
	if name == "" {
		return ""
	}
	slug := strings.Trim(ndiSlug.ReplaceAllString(name, "-"), "-")
	slug = strings.ToLower(strings.TrimRight(slug[:min(len(slug), 40)], "-"))
	if slug == "" {
		slug = "ndi-source"
	}
	return "ndi-" + slug + "-" + digest([]byte(name))[:8]
}
func runtimePath() (string, error) {
	path := os.Getenv("CONCORDIA_NDI_LIB")
	if path != "" {
		if !filepath.IsAbs(path) {
			return "", errors.New("CONCORDIA_NDI_LIB must be absolute")
		}
		return path, nil
	}
	for _, base := range []string{os.Getenv("NDI_RUNTIME_DIR_V6"), os.Getenv("NDI_RUNTIME_DIR_V5"), "/usr/local/lib", "/usr/lib/x86_64-linux-gnu", "/usr/lib", "/opt/ndi/lib", "C:/Program Files/NDI/NDI 6 Runtime/v6", "/Library/NDI SDK for Apple/lib/macOS"} {
		if !filepath.IsAbs(base) {
			continue
		}
		for _, lib := range []string{"Processing.NDI.Lib.x64.dll", "libndi.so.6", "libndi.so.5", "libndi.so", "libndi.dylib"} {
			file := filepath.Join(base, lib)
			if info, e := os.Stat(file); e == nil && info.Mode().IsRegular() {
				return file, nil
			}
		}
	}
	return "", errors.New("NDI runtime unavailable. Set CONCORDIA_NDI_LIB to an installed runtime from https://ndi.video/for-developers/")
}

type ndiSource struct{ name, url *byte }
type finder struct {
	local       bool
	groups, ips *byte
}
type sender struct {
	name, groups *byte
	video, audio bool
}
type receiver struct {
	src              ndiSource
	color, bandwidth int32
	fields           bool
	name             *byte
}
type ndiVideo struct {
	w, h, code, num, den int32
	aspect               float32
	format               int32
	timecode             int64
	data                 *byte
	stride               int32
	metadata             *byte
	timestamp            int64
}
type ndiAudio struct {
	rate, channels, samples int32
	timecode                int64
	data                    *float32
	stride                  int32
	metadata                *byte
	timestamp               int64
}
type ndiAPI struct {
	init       func() bool
	destroy    func()
	version    func() string
	find       func(*finder) uintptr
	endFind    func(uintptr)
	wait       func(uintptr, uint32) bool
	list       func(uintptr, *uint32) *ndiSource
	send       func(*sender) uintptr
	endSend    func(uintptr)
	sendV      func(uintptr, *ndiVideo)
	sendA      func(uintptr, *ndiAudio)
	receive    func(*receiver) uintptr
	endReceive func(uintptr)
	capture    func(uintptr, *ndiVideo, *ndiAudio, uintptr, uint32) int32
	freeV      func(uintptr, *ndiVideo)
	freeA      func(uintptr, *ndiAudio)
}

func (a *ndiAPI) bind(h uintptr) (err error) {
	defer func() {
		if r := recover(); r != nil {
			err = fmt.Errorf("incompatible NDI runtime: %v", r)
		}
	}()
	for name, target := range map[string]any{"initialize": &a.init, "destroy": &a.destroy, "version": &a.version, "find_create_v2": &a.find, "find_destroy": &a.endFind, "find_wait_for_sources": &a.wait, "find_get_current_sources": &a.list, "send_create": &a.send, "send_destroy": &a.endSend, "send_send_video_v2": &a.sendV, "send_send_audio_v2": &a.sendA, "recv_create_v3": &a.receive, "recv_destroy": &a.endReceive, "recv_capture_v2": &a.capture, "recv_free_video_v2": &a.freeV, "recv_free_audio_v2": &a.freeA} {
		purego.RegisterLibFunc(target, h, "NDIlib_"+name)
	}
	return nil
}
func ndiString(p *byte) string {
	if p == nil {
		return ""
	}
	for i := 0; i < 4096; i++ {
		if *(*byte)(unsafe.Add(unsafe.Pointer(p), i)) == 0 {
			return string(unsafe.Slice(p, i))
		}
	}
	return ""
}
func ndiRun(ctx context.Context, cmd string, c options, path string) (any, error) {
	file, e := runtimePath()
	if e != nil {
		return nil, e
	}
	if !c.remote {
		return nil, errors.New("NDI discovery may access the LAN, use --allow-remote")
	}
	if unsafe.Sizeof(uintptr(0)) != 8 {
		return nil, errors.New("NDI requires a 64-bit runtime")
	}
	handle, closeLib, e := openNDI(file)
	if e != nil {
		return nil, e
	}
	defer closeLib()
	var api ndiAPI
	if e = api.bind(handle); e != nil {
		return nil, e
	}
	if !api.init() {
		return nil, errors.New("NDI initialization failed")
	}
	defer api.destroy()
	name := c.name
	if name == "" {
		name = "Concordia-Proof"
	}
	if !nameRE.MatchString(name) || c.width < 16 || c.width%2 != 0 || c.height < 16 || c.width > 3840 || c.height > 2160 || c.fps < 1 || c.fps > 120 {
		return nil, errors.New("invalid NDI profile")
	}
	var tx uintptr
	if cmd == "ndi-probe" {
		tx = api.send(&sender{name: &[]byte(name + "\x00")[0], video: true, audio: true})
		if tx == 0 {
			return nil, errors.New("NDI sender unavailable")
		}
		defer api.endSend(tx)
	}
	f := api.find(&finder{local: true})
	if f == 0 {
		return nil, errors.New("NDI finder unavailable")
	}
	defer api.endFind(f)
	out := object{"version": api.version(), "clock_domain": "ndi:sender-clock"}
	for ctx.Err() == nil {
		api.wait(f, 500)
		var n uint32
		src := api.list(f, &n)
		if n > 4096 || n > 0 && src == nil {
			return nil, errors.New("invalid NDI source list")
		}
		list := []object{}
		for _, s := range unsafe.Slice(src, n) {
			label := ndiString(s.name)
			url := ndiString(s.url)
			if tx != 0 && strings.HasSuffix(strings.TrimSpace(label), "("+name+")") {
				rx := api.receive(&receiver{src: s, bandwidth: 100, fields: true})
				if rx == 0 {
					return nil, errors.New("NDI receiver unavailable")
				}
				defer api.endReceive(rx)
				out["ndi_name"] = label
				out["logical_name"] = ndiName(label)
				if c.name != "" {
					out["logical_name"] = c.name
				}
				return out, api.probe(ctx, tx, rx, c, out, path)
			}
			list = append(list, object{"ndi_name": label, "url_address": url, "logical_name": ndiName(label)})
		}
		if tx == 0 {
			out["sources"] = list
			return out, nil
		}
	}
	return out, errors.New("NDI sender was not discovered")
}

func (a *ndiAPI) probe(ctx context.Context, tx, rx uintptr, c options, out object, path string) error {
	var db *store
	var e error
	var ref source
	if path != "" {
		db, e = openStore(path, 30, c.bytes)
		if e != nil {
			return e
		}
		defer db.Close()
	}
	raw := make([]byte, c.width*c.height*2)
	tone := make([]float32, 48000/c.fps*2)
	var latency latencyWindow
	var sent, video, audio int
	tick := time.NewTicker(time.Second / time.Duration(c.fps))
	defer tick.Stop()
	for ctx.Err() == nil {
		select {
		case <-ctx.Done():
			continue
		case <-tick.C:
		}
		for i := 0; i < len(raw); i += 2 {
			raw[i] = 128
			raw[i+1] = byte(16 + ((i/2)%c.width+sent*3)%220)
		}
		for i := range tone {
			tone[i] = float32(0.25 * math.Sin(2*math.Pi*440*float64(sent*len(tone)/2+i%(len(tone)/2))/48000))
		}
		now := time.Now().UnixNano() / 100
		a.sendV(tx, &ndiVideo{w: int32(c.width), h: int32(c.height), code: 0x59565955, num: int32(c.fps), den: 1, aspect: float32(c.width) / float32(c.height), format: 1, timecode: now, data: &raw[0], stride: int32(c.width * 2)})
		a.sendA(tx, &ndiAudio{rate: 48000, channels: 2, samples: int32(len(tone) / 2), timecode: now, data: &tone[0], stride: int32(len(tone) * 2)})
		sent++
		for i := 0; i < 32; i++ {
			var v ndiVideo
			var sound ndiAudio
			kind := a.capture(rx, &v, &sound, 0, 0)
			if kind == 4 {
				return errors.New("NDI capture error")
			}
			if kind == 2 {
				audio++
				a.freeA(rx, &sound)
				continue
			}
			if kind != 1 {
				break
			}
			size := int64(v.stride) * int64(v.h)
			if v.data == nil || v.w <= 0 || v.h <= 0 || v.w > 16384 || v.h > 16384 || v.stride < v.w*4 || size > 256<<20 || v.num <= 0 || v.den <= 0 {
				a.freeV(rx, &v)
				return errors.New("invalid NDI frame geometry")
			}
			pts := v.timecode / 10
			if added := nowUS() - pts; added >= 0 && added < 60000000 {
				latency.add(added)
			}
			out["measured_format"] = []int32{v.w, v.h, v.num, v.den}
			if db != nil && video < 30 {
				if video == 0 {
					ref, e = db.register(out["logical_name"].(string), "ndi:sender-clock", "ndi", object{"video": object{"codec": "ndi", "width": v.w, "height": v.h, "fps_num": v.num, "fps_den": v.den}, "audio": object{"codec": "pcm_f32le", "sample_rate": 48000, "channels": 2}})
					out["source_id"] = ref.ID
				}
				if e == nil {
					e = db.put(&ref, sample{Track: "video", Epoch: ref.Epoch, Seq: int64(video), PTS: pts, Duration: 1000000 * int64(v.den) / int64(v.num), Arrival: nowUS(), Payload: unsafe.Slice(v.data, size), Reason: "none"}, nil)
				}
			}
			a.freeV(rx, &v)
			if e != nil {
				return e
			}
			video++
		}
	}
	out["sent_video"] = sent
	out["sent_audio"] = sent
	out["received_video"] = video
	out["received_audio"] = audio
	latency.report(out, "latency")
	if video == 0 || audio == 0 {
		return errors.New("no usable NDI audio/video pair received")
	}
	return nil
}

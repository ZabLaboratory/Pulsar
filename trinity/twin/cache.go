package main

// Bound metadata independently so empty packets cannot grow it indefinitely.
const maxFrames = 65536

type entry struct{ request, reply []byte }

func (e entry) size() int64 { return int64(len(e.request) + len(e.reply)) }

// A prefix grows by appending. A sliding checkpoint uses absolute frame
// indices modulo its fixed capacity. Only the contiguous tail is valid.
type cache struct {
	slots []entry
	count int
	used  int64
}

func (h *cache) at(frame int64) *entry {
	return &h.slots[frame%int64(len(h.slots))]
}

// A promoted standby or recycled ring slot can have a large backing array.
// Keep only the packet bytes charged to the replay budget.
func tight(p []byte) []byte {
	if cap(p) == len(p) {
		return p
	}
	q := make([]byte, len(p))
	copy(q, p)
	return q
}

// Transfer published packets to the cache and recycle an evicted pair as
// live scratch space. An oversized checkpoint can become valid again once
// enough consecutive smaller frames have arrived.
func (s *supervisor) remember(p []byte, selected *worker) []byte {
	if s.replayBytes == 0 {
		return p
	}
	h := &s.history
	item := entry{p, selected.response}
	size := item.size()
	var spare entry
	if s.window == 0 {
		if h.used+size > s.replayBytes || h.count == maxFrames {
			s.history = cache{}
			s.replayBytes = 0
			s.log.Encode(event{"event": "replay_disabled", "frame": s.frame, "reason": "prefix_limit"})
			return p
		}
		h.slots = append(h.slots, entry{})
	} else {
		if h.slots == nil {
			h.slots = make([]entry, s.window)
		}
		for h.count > 0 && (h.count == s.window || h.used+size > s.replayBytes) {
			old := h.at(s.frame - int64(h.count))
			spare = *old
			h.used -= old.size()
			*old = entry{}
			h.count--
		}
		if size > s.replayBytes {
			return p
		}
	}
	*h.at(s.frame) = entry{tight(p), tight(selected.response)}
	h.count++
	h.used += size
	selected.response = spare.reply
	return spare.request
}

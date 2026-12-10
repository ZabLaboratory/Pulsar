"""Summarize draw submission timestamps; does not claim scanout observations."""
import argparse,csv,json,pathlib
parser=argparse.ArgumentParser();parser.add_argument('csv',type=pathlib.Path);parser.add_argument('--output',type=pathlib.Path,required=True);args=parser.parse_args()
lines=args.csv.read_text(encoding='ascii').splitlines()
frequency=int(lines[0].split('qpc_frequency=')[1].split(';')[0])
rows=list(csv.DictReader(line for line in lines if not line.startswith('#')))
begin=[int(row['qpc_begin']) for row in rows]
duration=[(int(row['qpc_end'])-int(row['qpc_begin']))*1000/frequency for row in rows]
interval=[(b-a)*1000/frequency for a,b in zip(begin,begin[1:])]
def stats(items):
    values=sorted(items)
    def percentile(p):
        pos=(len(values)-1)*p;lo=int(pos);hi=min(lo+1,len(values)-1)
        return values[lo]+(values[hi]-values[lo])*(pos-lo)
    return {'count':len(items),'min_ms':values[0],'p50_ms':percentile(.5),'p95_ms':percentile(.95),'p99_ms':percentile(.99),'max_ms':values[-1]}
result={'scope':'OBS draw callback CPU submission, all recorded phases including loading and switching; not displayed frames',
    'count':len(rows),'qpc_frequency':frequency,'qpc_duration_seconds':(begin[-1]-begin[0])/frequency,
    'mean_draws_per_second':(len(begin)-1)*frequency/(begin[-1]-begin[0]),
    'callback_duration':stats(duration),'draw_intervals':stats(interval),'intervals_over_10_4_ms':sum(x>10.4 for x in interval),
    'ordinals_contiguous':all(int(b['ordinal'])==int(a['ordinal'])+1 for a,b in zip(rows,rows[1:])),
    'timestamps_monotonic':all(b>a for a,b in zip(begin,begin[1:]))}
args.output.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result,indent=2))

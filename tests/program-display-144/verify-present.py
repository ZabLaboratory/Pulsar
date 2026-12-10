"""Check consistency of the final native draw and DXGI diagnostic receipts."""
import argparse,collections,csv,json,pathlib
parser=argparse.ArgumentParser();parser.add_argument('run_dir',type=pathlib.Path);parser.add_argument('--output',type=pathlib.Path,required=True);args=parser.parse_args()
snapshot=json.loads((args.run_dir/'program-present.json').read_text(encoding='utf-8-sig'))
with (args.run_dir/'program-present.csv').open(encoding='ascii',newline='') as stream:rows=list(csv.DictReader(stream))
draw_lines=(args.run_dir/'program-draw.csv').read_text(encoding='ascii').splitlines()
draws=list(csv.DictReader(line for line in draw_lines if not line.startswith('#')))
presented=[row for row in rows if int(row['present_called'])]
checks={
    'snapshot_available':snapshot['available'],
    'full_trace_retained':snapshot['trace_overflow']==0 and len(rows)==snapshot['trace_stored']==snapshot['copied_trace_samples']==snapshot['readiness_checks'],
    'present_call_count_matches_trace':len(presented)==snapshot['present_calls'],
    'draw_count_matches_real_present_calls':len(draws)==snapshot['present_calls'],
    'readiness_accounting':snapshot['present_calls']+snapshot['readiness_rejected']==snapshot['readiness_checks'],
    'no_present_failure':snapshot['present_failed']==0 and all(int(row['present_hr'])==0 for row in presented),
    'trace_ordinals_contiguous':all(int(row['check_ordinal'])==i+1 for i,row in enumerate(rows)),
    'draw_ordinals_contiguous':all(int(row['ordinal'])==i+1 for i,row in enumerate(draws)),
    'actual_latency_matches_request':snapshot['actual_latency']==snapshot['requested_latency'],
    'final_dxgi_frame_statistics_success':snapshot['latest']['frame_statistics_hr']==0,
    'final_last_present_count_matches':snapshot['latest']['last_present_count_hr']==0 and snapshot['latest']['last_present_count']==snapshot['present_calls'],
}
result={'scope':'Consistency of native draw/Present/DXGI telemetry; physical scanout and content identity belong to the separate observer',
    'telemetry_integrity':'PASS' if all(checks.values()) else 'CHECK_REQUIRED','checks':checks,
    'draws':len(draws),'readiness_checks':len(rows),'real_present_calls':len(presented),
    'frame_statistics_hresult_counts':dict(collections.Counter(row['frame_statistics_hr'] for row in presented)),
    'snapshot':snapshot}
args.output.write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps({'run':args.run_dir.name,'telemetry_integrity':result['telemetry_integrity'],'draws':len(draws),'checks':checks},indent=2))

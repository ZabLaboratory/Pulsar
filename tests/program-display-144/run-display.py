"""Private-profile controller of the real Pulsar Program display qualification."""
import argparse, asyncio, importlib.util, json, os, pathlib, re, sys, time, urllib.parse, urllib.request
parser=argparse.ArgumentParser()
parser.add_argument('--output',type=pathlib.Path,required=True)
parser.add_argument('--run',required=True)
parser.add_argument('--mode',choices=('batch','capacity'),default='batch')
parser.add_argument('--seconds',type=int,default=12)
parser.add_argument('--queue',choices=('on','off'),default='on')
parser.add_argument('--marker',choices=('on','off'),default='on')
parser.add_argument('--frame-latency',type=int,choices=(0,1,2,3),default=0)
parser.add_argument('--present-trace',choices=('on','off'),default='on')
args=parser.parse_args()
if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,80}',args.run):parser.error('Invalid run identifier')
if not 1<=args.seconds<=60:parser.error('seconds must be between 1 and 60')
root=pathlib.Path(__file__).resolve().parents[2]
out=args.output.resolve()
sys.path.insert(0,str(root/'scripts'))
spec=importlib.util.spec_from_file_location('display_probe',root/'scripts/probe-dual-lane.py')
p=importlib.util.module_from_spec(spec);sys.modules[spec.name]=p;spec.loader.exec_module(p)
private=pathlib.Path(os.environ['TEMP'])/'codex-zab/pulsar-vision-display144'/args.run
out.mkdir(parents=True,exist_ok=True)
run_dir=out/'runs'/args.run;run_dir.mkdir(parents=True,exist_ok=True)
os.environ.update(PULSAR_RUNTIME_DIR=str(private),PULSAR_FPS='144',PULSAR_RESOLUTION='1280x720',PULSAR_BROWSER_GPU='1',
    PULSAR_LEGACY_ALIAS='disabled',PULSAR_DIRECTSHOW_LEGACY_ALIAS='0',
    PULSAR_QUAL_DISPLAY_ENABLE='1',PULSAR_QUAL_DRAW_MARKER='1' if args.marker=='on' else '0',
    PULSAR_QUAL_FRAME_LATENCY=str(args.frame_latency),
    PULSAR_QUAL_PRESENT_TRACE='1' if args.present_trace=='on' else '0',
    PULSAR_QUAL_PRESENT_TRACE_PATH=str(run_dir/'program-present.csv'),PULSAR_QUAL_PRESENT_SNAPSHOT=str(run_dir/'program-present.json'),
    PULSAR_QUAL_DRAW_TRACE=str(run_dir/'program-draw.csv'),PULSAR_QUAL_DISPLAY_STOP=str(run_dir/'display.stop'))
process=p.PulsarProcess(out/'runtime/bin/64bit/pulsar.exe','x264',run_dir/'recordings',runtime_id='display-'+args.run)
state={'status':'starting','controller_pid':os.getpid(),'marker_enabled':args.marker=='on','frame_latency_property':args.frame_latency,'present_trace_enabled':args.present_trace=='on'}
previous_command=None
command_path=out/'controller-command.json'
if command_path.exists():
    previous_command=json.loads(command_path.read_text(encoding='utf-8-sig')).get('command_id')
scene='Vision Programme 144';source='Vision Source 144'

def write_state(**changes):
    state.update(changes);(out/'controller-state.json').write_text(json.dumps(state,indent=2),encoding='utf-8')

def fixture_status(run):
    with urllib.request.urlopen('http://127.0.0.1:4548/status?'+urllib.parse.urlencode({'run':run}),timeout=2) as response:
        return json.load(response)

async def main():
    write_state()
    try:
        process.spawn();ready=process.wait_for(p.READY_RE,90)
        process.wait_for(re.compile(r'qualification-display.*ready hwnd='),30)
        write_state(pulsar_pid=process.proc.pid,websocket_url=ready.group(1),display={'client_x':320,'client_y':180,'width':1280,'height':720,'marker_bits':'LSB-first','marker_x':8,'marker_y':8,'cell_width':4,'cell_height':8})
        async with p.websockets.connect(ready.group(1),subprotocols=['obswebsocket.json'],open_timeout=15) as ws:
            await p.identify(ws,process.password);inbox=p.Inbox(process.diagnostic_context)
            async def rpc(kind,data):
                response=await p.request(inbox,ws,kind,'display-'+str(time.perf_counter_ns()),data)
                p.assert_success(response,kind);return response.get('responseData',response)
            await rpc('CreateScene',{'sceneName':scene})
            async def load(run,mode='batch',seconds=12,queue=True,initial=False):
                if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,80}',run):raise ValueError('Invalid run identifier')
                if mode not in ('batch','capacity') or type(seconds) is not int or not 1<=seconds<=60 or type(queue) is not bool:
                    raise ValueError('Invalid load command parameters')
                url='http://127.0.0.1:4548/?'+urllib.parse.urlencode({'run':run,'mode':mode,'seconds':seconds})
                settings={'url':url,'width':1280,'height':720,'fps_custom':False,'vision_ready_texture_queue':queue,'vision_capture_fps':288,
                    'shutdown':False,'restart_when_active':False}
                if initial:
                    await rpc('CreateInput',{'sceneName':scene,'inputName':source,'inputKind':'browser_source','inputSettings':settings,'sceneItemEnabled':True})
                    await rpc('SetCurrentProgramScene',{'sceneName':scene})
                else:
                    await rpc('SetInputSettings',{'inputName':source,'inputSettings':settings,'overlay':True})
                write_state(status='loading',run=run,url=url,queue_enabled=queue)
                deadline=time.monotonic()+90
                while time.monotonic()<deadline:
                    status=fixture_status(run)
                    if status.get('status')=='ready':
                        write_state(status='ready',fixture_status=status);return
                    if status.get('status') in ('error','failed'):raise RuntimeError('Fixture failed: '+str(status))
                    await asyncio.sleep(.25)
                raise TimeoutError('Fixture did not become ready: '+run)
            await load(args.run,args.mode,args.seconds,args.queue=='on',initial=True)
            video=await rpc('GetVideoSettings',{})
            write_state(actual_video_settings=video)
            print('DISPLAY_READY '+json.dumps({'pid':process.proc.pid,'run':state['run'],'url':state['url']}),flush=True)
            handled={previous_command} if previous_command else set()
            while True:
                command=out/'controller-command.json'
                if command.exists():
                    item=json.loads(command.read_text(encoding='utf-8-sig'))
                    identifier=item.get('command_id')
                    if identifier and identifier not in handled:
                        handled.add(identifier)
                        if item.get('action')=='stop':break
                        if item.get('action')=='load':
                            await load(item['run'],item.get('mode','batch'),item.get('seconds',12),item.get('queue',True))
                            write_state(last_command=identifier)
                            print('DISPLAY_READY '+json.dumps({'pid':process.proc.pid,'run':state['run'],'url':state['url']}),flush=True)
                await asyncio.sleep(.5)
    except Exception as exc:
        write_state(status='failed',error=str(exc));print('DISPLAY_FAILED '+str(exc),flush=True)
        raise
    finally:
        process.shutdown()
        lines=[re.sub(r'password=\S+','password=[EPHEMERAL_WS_REDACTED]',line.replace(process.password,'[EPHEMERAL_WS_REDACTED]')) for line in process.snapshot()]
        (run_dir/'pulsar-runtime.log').write_text('\n'.join(lines)+'\n',encoding='utf-8')
        write_state(process_exit=process.proc.poll() if process.proc else None,stopped=True)

asyncio.run(main())

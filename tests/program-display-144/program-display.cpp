#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <obs-module.h>
#include <graphics/vec4.h>
#include <pulsar-program-present.hpp>
#include <atomic>
#include <array>
#include <thread>
#include <cstdio>
#include <cstdlib>
#include <cstring>

OBS_DECLARE_MODULE()
MODULE_EXPORT const char *obs_module_description(void) { return "Isolated Program display qualification"; }
MODULE_EXPORT const char *obs_module_name(void) { return "Pulsar Program Display Qualification"; }

namespace {
struct Row { long long begin, end; uint64_t video_ns; uint64_t ordinal; };
constexpr size_t Capacity=131072;
std::array<Row,Capacity> rows{};
size_t count=0;
std::atomic<bool> stop{false};
std::thread window_thread;
obs_display_t *display=nullptr;
HWND window=nullptr;
bool enabled=false, marker=true, present_trace=true;
unsigned frame_latency=0;
LARGE_INTEGER frequency{};
char trace_path[32768]{};
char stop_path[32768]{};
char present_path[32768]{}, snapshot_path[32768]{};
std::array<PulsarProgramPresentSample,PulsarProgramPresentTraceCapacity> present_rows{};

void draw(void *,uint32_t cx,uint32_t cy)
{
    LARGE_INTEGER begin{},end{};
    QueryPerformanceCounter(&begin);
    const uint64_t ordinal=count+1;
    const uint64_t video=obs_get_video_frame_time();
    // The true composed Program texture is drawn once at its native size.
    obs_render_main_texture();
    if(marker) {
        gs_effect_t *effect=obs_get_base_effect(OBS_EFFECT_SOLID);
        gs_eparam_t *color=gs_effect_get_param_by_name(effect,"color");
        for(unsigned bit=0;bit<16;++bit) {
            vec4 value{};const float v=(ordinal&(uint64_t{1}<<bit))?1.f:0.f;
            vec4_set(&value,v,v,v,1.f);gs_effect_set_vec4(color,&value);
            gs_matrix_push();gs_matrix_translate3f(float(8+4*bit),8.f,0.f);
            while(gs_effect_loop(effect,"Solid"))gs_draw_sprite(nullptr,0,4,8);
            gs_matrix_pop();
        }
    }
    QueryPerformanceCounter(&end);
    if(count<Capacity)rows[count]={begin.QuadPart,end.QuadPart,video,ordinal};
    ++count;
    (void)cx;(void)cy;
}

void dump()
{
    if(!trace_path[0])return;
    FILE *file=nullptr;if(fopen_s(&file,trace_path,"wb")||!file)return;
    fprintf(file,"# qpc_frequency=%lld;marker=%d;client_x=320;client_y=180;width=1280;height=720;frame_latency_property=%u\n",frequency.QuadPart,int(marker),frame_latency);
    fprintf(file,"ordinal,qpc_begin,qpc_end,obs_video_time_ns\n");
    for(size_t i=0;i<count&&i<Capacity;++i)
        fprintf(file,"%llu,%lld,%lld,%llu\n",(unsigned long long)rows[i].ordinal,rows[i].begin,rows[i].end,(unsigned long long)rows[i].video_ns);
    fprintf(file,"# total_draws=%zu;stored=%zu\n",count,count<Capacity?count:Capacity);
    fclose(file);
}

void dump_present()
{
    PulsarProgramPresentSnapshot snapshot{};
    HMODULE backend=GetModuleHandleW(L"libobs-d3d11.dll");
    auto read_snapshot=backend?reinterpret_cast<PulsarProgramPresentSnapshotFn>(GetProcAddress(backend,"pulsar_d3d11_program_present_snapshot")):nullptr;
    auto read_trace=backend?reinterpret_cast<PulsarProgramPresentTraceFn>(GetProcAddress(backend,"pulsar_d3d11_program_present_trace")):nullptr;
    bool available=false;size_t stored=0;
    obs_enter_graphics();
    if(read_snapshot)available=read_snapshot(window,&snapshot,sizeof(snapshot));
    if(available&&read_trace)stored=read_trace(window,0,present_rows.data(),present_rows.size(),sizeof(PulsarProgramPresentSample));
    obs_leave_graphics();
    if(snapshot_path[0]){
        FILE *file=nullptr;if(!fopen_s(&file,snapshot_path,"wb")&&file){
            fprintf(file,"{\n\"available\":%s,\"version\":%u,\"requested_latency\":%u,\"actual_latency\":%u,\"buffer_count\":%u,\n",available?"true":"false",snapshot.version,snapshot.requested_latency,snapshot.actual_latency,snapshot.buffer_count);
            fprintf(file,"\"set_latency_hr\":%d,\"get_latency_hr\":%d,\"qpc_frequency\":%lld,\n",snapshot.set_latency_hr,snapshot.get_latency_hr,(long long)snapshot.qpc_frequency);
            fprintf(file,"\"readiness_checks\":%llu,\"readiness_rejected\":%llu,\"readiness_failed\":%llu,\n",(unsigned long long)snapshot.readiness_checks,(unsigned long long)snapshot.readiness_rejected,(unsigned long long)snapshot.readiness_failed);
            fprintf(file,"\"present_calls\":%llu,\"present_failed\":%llu,\"trace_stored\":%llu,\"trace_overflow\":%llu,\"copied_trace_samples\":%zu,\n",(unsigned long long)snapshot.present_calls,(unsigned long long)snapshot.present_failed,(unsigned long long)snapshot.trace_stored,(unsigned long long)snapshot.trace_overflow,stored);
            const auto &last=snapshot.latest;
            fprintf(file,"\"latest\":{\"check_ordinal\":%llu,\"ready_qpc\":%lld,\"present_begin_qpc\":%lld,\"present_end_qpc\":%lld,\"wait_status\":%u,\"present_called\":%u,\n",(unsigned long long)last.check_ordinal,(long long)last.ready_qpc,(long long)last.present_begin_qpc,(long long)last.present_end_qpc,last.wait_status,last.present_called);
            fprintf(file,"\"present_hr\":%d,\"frame_statistics_hr\":%d,\"last_present_count_hr\":%d,\"last_present_count\":%u,\"present_count\":%u,\"present_refresh_count\":%u,\"sync_refresh_count\":%u,\"sync_qpc\":%lld,\"sync_gpu_time\":%lld}}\n",last.present_hr,last.frame_statistics_hr,last.last_present_count_hr,last.last_present_count,last.present_count,last.present_refresh_count,last.sync_refresh_count,(long long)last.sync_qpc,(long long)last.sync_gpu_time);
            fclose(file);
        }
    }
    if(present_path[0]&&stored){
        FILE *file=nullptr;if(!fopen_s(&file,present_path,"wb")&&file){
            fprintf(file,"check_ordinal,ready_qpc,present_begin_qpc,present_end_qpc,wait_status,present_called,present_hr,frame_statistics_hr,last_present_count_hr,last_present_count,present_count,present_refresh_count,sync_refresh_count,sync_qpc,sync_gpu_time\n");
            for(size_t i=0;i<stored;++i){const auto &row=present_rows[i];
                fprintf(file,"%llu,%lld,%lld,%lld,%u,%u,%d,%d,%d,%u,%u,%u,%u,%lld,%lld\n",(unsigned long long)row.check_ordinal,(long long)row.ready_qpc,(long long)row.present_begin_qpc,(long long)row.present_end_qpc,row.wait_status,row.present_called,row.present_hr,row.frame_statistics_hr,row.last_present_count_hr,row.last_present_count,row.present_count,row.present_refresh_count,row.sync_refresh_count,(long long)row.sync_qpc,(long long)row.sync_gpu_time);
            }fclose(file);
        }
    }
    blog(LOG_INFO,"[qualification-display] final DXGI snapshot available=%d samples=%zu",int(available),stored);
}

LRESULT CALLBACK procedure(HWND hwnd,UINT message,WPARAM wp,LPARAM lp)
{
    if(message==WM_CLOSE){stop.store(true);return 0;}
    if(message==WM_DESTROY){PostQuitMessage(0);return 0;}
    return DefWindowProcW(hwnd,message,wp,lp);
}

void run_window()
{
    SetThreadDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    const HINSTANCE instance=GetModuleHandleW(nullptr);
    WNDCLASSW cls{};cls.hInstance=instance;cls.lpfnWndProc=procedure;
    cls.lpszClassName=L"PulsarQualificationProgram144";cls.hCursor=LoadCursorW(nullptr,IDC_ARROW);
    RegisterClassW(&cls);
    window=CreateWindowExW(WS_EX_TOPMOST|WS_EX_APPWINDOW,cls.lpszClassName,
        L"Pulsar Program 1280x720 @144 [qualification]",WS_POPUP|WS_VISIBLE,
        320,180,1280,720,nullptr,nullptr,instance,nullptr);
    if(!window){blog(LOG_ERROR,"[qualification-display] CreateWindow failed=%lu",GetLastError());return;}
    if(frame_latency>0&&!SetPropW(window,L"Pulsar.ProgramFrameLatency",reinterpret_cast<HANDLE>(uintptr_t(frame_latency)))) {
        blog(LOG_ERROR,"[qualification-display] frame latency property failed=%lu",GetLastError());DestroyWindow(window);window=nullptr;return;
    }
    if(present_trace)SetPropW(window,PulsarProgramPresentTraceProperty,reinterpret_cast<HANDLE>(uintptr_t(1)));
    gs_init_data init{};init.window.hwnd=window;init.cx=1280;init.cy=720;
    init.num_backbuffers=2;init.format=GS_BGRA;init.zsformat=GS_ZS_NONE;
    display=obs_display_create(&init,0xff000000);
    if(!display){blog(LOG_ERROR,"[qualification-display] obs_display_create failed");DestroyWindow(window);window=nullptr;return;}
    obs_display_add_draw_callback(display,draw,nullptr);
    RECT rect{};GetClientRect(window,&rect);POINT origin{};ClientToScreen(window,&origin);
    blog(LOG_INFO,"[qualification-display] ready hwnd=%llu client=%ld,%ld %ldx%ld marker=%d qpc_frequency=%lld",
        (unsigned long long)(uintptr_t)window,origin.x,origin.y,rect.right,rect.bottom,int(marker),frequency.QuadPart);
    MSG message{};
    while(!stop.load()) {
        while(PeekMessageW(&message,nullptr,0,0,PM_REMOVE)) {
            if(message.message==WM_QUIT){stop.store(true);break;}
            TranslateMessage(&message);DispatchMessageW(&message);
        }
        if(stop_path[0]&&GetFileAttributesA(stop_path)!=INVALID_FILE_ATTRIBUTES)stop.store(true);
        MsgWaitForMultipleObjectsEx(0,nullptr,25,QS_ALLINPUT,MWMO_INPUTAVAILABLE);
    }
    obs_display_set_enabled(display,false);
    obs_display_remove_draw_callback(display,draw,nullptr);
    dump_present();
    obs_display_destroy(display);display=nullptr;
    if(present_trace)RemovePropW(window,PulsarProgramPresentTraceProperty);
    if(frame_latency>0)RemovePropW(window,L"Pulsar.ProgramFrameLatency");
    DestroyWindow(window);window=nullptr;
    dump();blog(LOG_INFO,"[qualification-display] stopped draws=%zu",count);
}
}

bool obs_module_load(void)
{
    const char *value=getenv("PULSAR_QUAL_DISPLAY_ENABLE");enabled=value&&strcmp(value,"1")==0;
    if(const char *v=getenv("PULSAR_QUAL_DRAW_MARKER"))marker=strcmp(v,"0")!=0;
    if(const char *v=getenv("PULSAR_QUAL_FRAME_LATENCY")){const int n=atoi(v);if(n>=1&&n<=3)frame_latency=unsigned(n);}
    if(const char *v=getenv("PULSAR_QUAL_PRESENT_TRACE"))present_trace=strcmp(v,"0")!=0;
    if(const char *v=getenv("PULSAR_QUAL_DRAW_TRACE"))strncpy_s(trace_path,v,_TRUNCATE);
    if(const char *v=getenv("PULSAR_QUAL_DISPLAY_STOP"))strncpy_s(stop_path,v,_TRUNCATE);
    if(const char *v=getenv("PULSAR_QUAL_PRESENT_TRACE_PATH"))strncpy_s(present_path,v,_TRUNCATE);
    if(const char *v=getenv("PULSAR_QUAL_PRESENT_SNAPSHOT"))strncpy_s(snapshot_path,v,_TRUNCATE);
    QueryPerformanceFrequency(&frequency);return true;
}
void obs_module_post_load(void)
{
    if(!enabled)return;
    obs_video_info video{};
    if(!obs_get_video_info(&video)){blog(LOG_ERROR,"[qualification-display] no video info");return;}
    if(video.base_width!=1280||video.base_height!=720||video.fps_num!=144||video.fps_den!=1){
        blog(LOG_ERROR,"[qualification-display] actual boot video rejected: %ux%u %u/%u",video.base_width,video.base_height,video.fps_num,video.fps_den);return;
    }
    blog(LOG_INFO,"[qualification-display] actual boot video1280x720 fps144/1 verified");
    window_thread=std::thread(run_window);
}
void obs_module_unload(void)
{
    stop.store(true);if(window_thread.joinable())window_thread.join();
}

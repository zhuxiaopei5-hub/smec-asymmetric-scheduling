// Offline adapter for SMEC's processing-time history and admission decision.
// All arguments representing durations use microseconds.
#include "app_report_receiver.h"

extern "C" void reset_history() {
    g_request_map.clear();
    g_slo_map.clear();
    g_resource_type_map.clear();
    g_request_timing_stats_map.clear();
}

extern "C" void observe(unsigned app, long long service, long long wait) {
    auto& stats = g_request_timing_stats_map[app];
    stats.AddTimingData(service, wait);
    stats.AddResponseWaitingTime(0);
}

extern "C" long long history_median(unsigned app) {
    return std::get<0>(g_request_timing_stats_map[app].GetCurrentMedians());
}

extern "C" int admit_drop(unsigned app, unsigned id, long long slo,
                          long long network, long long wait) {
    UEKey key{app, 1};
    g_slo_map[app] = slo;
    // Suppress OS affinity changes. All arms share the simulated CPU allocator.
    g_resource_type_map[app] = 1;
    RequestKey request{key, id};
    g_request_map[request].estimated_E2E_network_delay = network;
    auto decision = MakeDropDecision(key, wait, id);
    g_request_map.erase(request);
    return decision.should_drop;
}

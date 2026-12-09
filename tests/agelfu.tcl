# Group 6 (SEG2102): unit tests for the allkeys-agelfu eviction policy.
# Copy to redis/tests/unit/agelfu.tcl and run:
#   ./runtest --single unit/agelfu --verbose
# lfu-log-factor 0 makes every LFU promotion add exactly +1 to the counter,
# so the expected frequencies below are exact, not probabilistic.

start_server {tags {"maxmemory" "external:skip" "needs:debug"}} {

    proc ldt_of {key} {
        # DEBUG OBJECT prints the raw 24-bit lru field; the upper 16 bits are ldt.
        regexp {lru:(\d+)} [r debug object $key] -> lru
        return [expr {$lru >> 8}]
    }

    test {agelfu: policy and both knobs can be set at runtime} {
        r config set maxmemory-policy allkeys-agelfu
        assert_equal {maxmemory-policy allkeys-agelfu} [r config get maxmemory-policy]
        assert_equal {agelfu-burst-window 1024} [r config get agelfu-burst-window]
        assert_equal {agelfu-age-factor 50} [r config get agelfu-age-factor]
        r config set agelfu-burst-window 0
        r config set agelfu-age-factor 0
        assert_equal {agelfu-burst-window 0} [r config get agelfu-burst-window]
        assert_equal {agelfu-age-factor 0} [r config get agelfu-age-factor]
        r config set agelfu-burst-window 77
        r config set agelfu-age-factor 50
        assert_equal {agelfu-burst-window 77} [r config get agelfu-burst-window]
        assert_error {*must be between*} {r config set agelfu-burst-window -1}
        assert_match {*agelfu_skipped_promotions:*} [r info stats]
        assert_match {*agelfu_age_penalties:*} [r info stats]
    }

    test {agelfu: burst hits skip the counter increment but keep ldt fresh} {
        r flushall
        r config resetstat
        r config set maxmemory-policy allkeys-agelfu
        r config set lfu-log-factor 0
        r config set agelfu-burst-window 1000
        r config set agelfu-age-factor 0
        r set burstkey v
        after 2100   ;# let the seconds clock move on by at least 2 ticks
        for {set i 0} {$i < 50} {incr i} { r get burstkey }
        # 1 promotion (first hit) + 49 skipped burst hits
        assert_equal 49 [s agelfu_skipped_promotions]
        assert_equal 6 [r object freq burstkey]   ;# LFU_INIT_VAL 5 + 1
        # ldt must equal "now" in seconds even though 49 hits were skipped
        set now [expr {[lindex [r time] 0] & 65535}]
        assert {abs($now - [ldt_of burstkey]) <= 1}
    }

    test {agelfu: a key is promoted again once the burst window has passed} {
        r flushall
        r config resetstat
        r config set agelfu-burst-window 10
        r set windowkey v
        for {set i 0} {$i < 25} {incr i} { r get windowkey }
        # promotions at hit 1, 12 and 23 (window counts lookups): 3 promoted, 22 skipped
        assert_equal 22 [s agelfu_skipped_promotions]
        assert_equal 8 [r object freq windowkey]
    }

    test {agelfu: burst-window 0 disables the burst filter} {
        r flushall
        r config resetstat
        r config set agelfu-burst-window 0
        r set nofilter v
        for {set i 0} {$i < 20} {incr i} { r get nofilter }
        assert_equal 0 [s agelfu_skipped_promotions]
        assert_equal 25 [r object freq nofilter]
    }

    test {stock allkeys-lfu is unaffected (minute clock, no agelfu counters)} {
        r flushall
        r config resetstat
        r config set maxmemory-policy allkeys-lfu
        r set lfukey v
        for {set i 0} {$i < 50} {incr i} { r get lfukey }
        assert_equal 55 [r object freq lfukey]
        assert_equal 0 [s agelfu_skipped_promotions]
        set now_min [expr {([lindex [r time] 0] / 60) & 65535}]
        assert {abs($now_min - [ldt_of lfukey]) <= 1}
    }

    test {stock allkeys-lru is unaffected} {
        r flushall
        r config resetstat
        r config set maxmemory-policy allkeys-lru
        r set lrukey v
        r get lrukey
        assert {[r object idletime lrukey] <= 1}
        assert_error {*LFU*} {r object freq lrukey}
        assert_equal 0 [s agelfu_skipped_promotions]
        assert_equal 0 [s agelfu_age_penalties]
    }

    # Scenario: 300 "old" keys were hot (35 hits) but then went idle; 300 "new"
    # keys are hot now but have fewer hits (15). Then memory fills up.
    # Stock LFU keeps the stale old keys (higher counter); agelfu should evict them.
    proc run_shift_scenario {policy} {
        r flushall
        r config set maxmemory 0
        r config set maxmemory-policy $policy
        r config set lfu-log-factor 0
        r config set agelfu-burst-window 0   ;# isolate the age guard
        r config set agelfu-age-factor 1     ;# 0.01: threshold clamps to 2 s
        r config set maxmemory-samples 10
        r config resetstat
        set pad [string repeat x 250]
        for {set i 0} {$i < 300} {incr i} { r set old:$i "old-$i-$pad" }
        for {set h 0} {$h < 30} {incr h} {
            for {set i 0} {$i < 300} {incr i} { r get old:$i }
        }
        after 4500   ;# old keys go idle (> 2 s threshold)
        for {set i 0} {$i < 300} {incr i} { r set new:$i "new-$i-$pad" }
        for {set i 0} {$i < 100} {incr i} { r get missing:$i }   ;# some misses
        for {set h 0} {$h < 10} {incr h} {
            for {set i 0} {$i < 300} {incr i} { r get new:$i }
        }
        r config set maxmemory [expr {[s used_memory] + 30000}]
        for {set i 0} {$i < 250} {incr i} { r set fill:$i "fill-$i-$pad" }

        # Data-integrity check: every key that still exists has its exact value.
        set corrupt 0
        foreach {prefix n} {old 300 new 300 fill 250} {
            set alive($prefix) 0
            for {set i 0} {$i < $n} {incr i} {
                set v [r get $prefix:$i]
                if {$v eq {}} continue
                incr alive($prefix)
                if {$v ne "$prefix-$i-$pad"} { incr corrupt }
            }
        }
        r config set maxmemory 0
        return [list evicted [s evicted_keys] penalties [s agelfu_age_penalties] \
                     old_alive $alive(old) new_alive $alive(new) fill_alive $alive(fill) corrupt $corrupt]
    }

    test {agelfu: age guard evicts stale formerly-hot keys, keeps hot keys, no corrupted values} {
        set res [run_shift_scenario allkeys-agelfu]
        puts "    allkeys-agelfu: $res"
        assert {[dict get $res evicted] > 0}
        assert {[dict get $res penalties] > 0}
        assert_equal 0 [dict get $res corrupt]
        # at least 90% of the stale old keys are evicted (once few stale keys
        # remain, sampling also picks fill keys, which is the intended order)
        assert {[dict get $res old_alive] <= 30}
        # the currently hot keys survive
        assert {[dict get $res new_alive] >= 290}
    }

    test {stock allkeys-lfu keeps the stale keys in the same scenario (contrast)} {
        set res [run_shift_scenario allkeys-lfu]
        puts "    allkeys-lfu:    $res"
        assert {[dict get $res evicted] > 0}
        assert_equal 0 [dict get $res penalties]
        assert_equal 0 [dict get $res corrupt]
        # stock LFU protects the old keys because their counters are higher
        assert {[dict get $res old_alive] >= 290}
    }
}

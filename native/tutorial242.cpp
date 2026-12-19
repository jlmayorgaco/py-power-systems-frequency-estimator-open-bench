/* C ABI v1. One state instance per loaded module. No host services required. */
extern "C" {
static double previous, previous_time, anchor, held, last_time;
static bool have_previous, have_anchor, have_held, have_time;

int version() { return 1; }

void reset() {
    previous = previous_time = anchor = held = last_time = 0.0;
    have_previous = have_anchor = have_held = have_time = false;
}

double step(double voltage, double time) {
    const double missing = __builtin_nan("");
    if (!__builtin_isfinite(voltage) || !__builtin_isfinite(time) ||
        (have_time && time <= last_time)) {
        reset();
        return missing;
    }
    last_time = time;
    have_time = true;
    if (have_previous && previous <= 0.0 && voltage > 0.0) {
        const double fraction = -previous / (voltage - previous);
        // Interpolate on the two observed timestamps.
        const double crossing = time - (1.0 - fraction) * (time - previous_time);
        if (have_anchor && crossing > anchor) {
            held = 1.0 / (crossing - anchor);
            have_held = true;
        }
        anchor = crossing;
        have_anchor = true;
    }
    previous = voltage;
    previous_time = time;
    have_previous = true;
    return have_held ? held : missing;
}
}

#![no_std]
// One instance per record. Times are seconds, outputs are Hz.
#[panic_handler]
fn panic(_: &core::panic::PanicInfo) -> ! {
    core::arch::wasm32::unreachable()
}

static mut PREVIOUS: (f64, f64) = (f64::NAN, f64::NAN);
static mut CROSSING: f64 = f64::NAN;
static mut HZ: f64 = f64::NAN;

#[no_mangle]
pub extern "C" fn version() -> i32 {
    1
}

#[no_mangle]
pub extern "C" fn reset() {
    unsafe {
        PREVIOUS = (f64::NAN, f64::NAN);
        CROSSING = f64::NAN;
        HZ = f64::NAN;
    }
}

#[no_mangle]
pub extern "C" fn step(v: f64, t: f64) -> f64 {
    // Only the dedicated worker calls this single-threaded instance.
    unsafe {
        let (p, last) = PREVIOUS;
        if !v.is_finite() || !t.is_finite() || t <= last {
            reset();
            return f64::NAN;
        }
        if p <= 0.0 && v > 0.0 {
            let crossing = t - (1.0 - (-p / (v - p))) * (t - last);
            if crossing > CROSSING {
                HZ = 1.0 / (crossing - CROSSING);
            }
            CROSSING = crossing;
        }
        PREVIOUS = (v, t);
        HZ
    }
}

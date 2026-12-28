//! Fixed-size scorer for the 8001-sample P03 panel.
//! Input rows are reference, then up to 17 methods. Output is metric-major
//! with a fixed 17-column stride.

const N: usize = 8001;
const WIDTH: usize = 17;
const INPUT_ROWS: usize = 18;
const METRICS: usize = 23;

// Match the reference scorer's operation order, including 3 samples = 0.3 ms.
fn samples_to_ms(samples: usize) -> f64 {
    samples as f64 * 1000.0 / 10000.0
}

static mut INPUT: [f64; INPUT_ROWS * N] = [0.0; INPUT_ROWS * N];
static mut OUTPUT: [f64; METRICS * WIDTH] = [0.0; METRICS * WIDTH];

/// # Safety
/// The host must serialize all buffer access and compute calls for this module
/// instance. In particular, no thread may read or write the returned region
/// while another call is computing scores. The browser worker uses one
/// non-shared Wasm instance and makes these calls synchronously.
#[no_mangle]
pub unsafe extern "C" fn score_buffer() -> *mut f64 {
    core::ptr::addr_of_mut!(INPUT).cast::<f64>()
}

/// # Safety
/// The caller must not read this region concurrently with `score_compute` or
/// mutate it. Calls must follow the single-threaded ABI contract documented on
/// `score_buffer`.
#[no_mangle]
pub unsafe extern "C" fn score_output() -> *const f64 {
    core::ptr::addr_of!(OUTPUT).cast::<f64>()
}

#[inline]
fn finite(x: f64) -> bool {
    !x.is_nan() && !x.is_infinite()
}

#[cfg(target_arch = "wasm32")]
#[link(wasm_import_module = "env")]
extern "C" {
    #[link_name = "sqrt"]
    fn wasm_sqrt(x: f64) -> f64;
}

#[inline]
fn sqrt(x: f64) -> f64 {
    #[cfg(target_arch = "wasm32")]
    unsafe {
        wasm_sqrt(x)
    }
    #[cfg(not(target_arch = "wasm32"))]
    {
        x.sqrt()
    }
}

#[inline]
fn at(row: usize, i: usize) -> f64 {
    unsafe { INPUT[row * N + i] }
}

fn window_score(
    methods: usize,
    start: usize,
    stop: usize,
    shared_metric: usize,
    coverage_metric: Option<usize>,
    score_metric: usize,
) {
    let len = stop - start;
    let mut common_mask = [false; N];
    let mut common_count = 0usize;
    for i in start..stop {
        let mut common = finite(at(0, i));
        for m in 0..methods {
            common &= finite(at(m + 1, i));
        }
        common_mask[i] = common;
        if common {
            common_count += 1;
        }
    }
    let frac = common_count as f64 / len as f64;
    unsafe {
        for m in 0..methods {
            OUTPUT[shared_metric * WIDTH + m] = frac;
            if let Some(metric) = coverage_metric {
                let mut count = 0usize;
                for i in start..stop {
                    if finite(at(0, i)) && finite(at(m + 1, i)) {
                        count += 1;
                    }
                }
                OUTPUT[metric * WIDTH + m] = count as f64 / len as f64;
            }
            if frac >= 0.95 {
                let mut sum = 0.0;
                let mut n = 0usize;
                for i in start..stop {
                    if common_mask[i] {
                        let e = at(m + 1, i) - at(0, i);
                        sum += e * e;
                        n += 1;
                    }
                }
                OUTPUT[score_metric * WIDTH + m] = sqrt(sum / n as f64) * 1000.0;
            }
        }
    }
}

/// Score 1 through 17 method rows. Returns 1 on success, 0 for invalid count.
///
/// # Safety
/// The caller must serialize access to the global input/output buffers and
/// finish all input writes before calling. No buffer access may overlap this
/// call. The browser studio satisfies this with synchronous calls in one
/// non-shared Wasm instance.
#[no_mangle]
pub unsafe extern "C" fn score_compute(methods: u32) -> i32 {
    let methods = methods as usize;
    if methods == 0 || methods > WIDTH {
        return 0;
    }
    unsafe {
        let output = core::ptr::addr_of_mut!(OUTPUT).cast::<f64>();
        for i in 0..METRICS * WIDTH {
            output.add(i).write(f64::NAN);
        }
    }

    // Exact source dict order: pre, onset, early, recovery, late, post, startup.
    window_score(methods, 2800, 3000, 0, Some(1), 2);
    window_score(methods, 3001, 3201, 3, Some(4), 5);
    window_score(methods, 3201, 4001, 6, None, 7);
    window_score(methods, 4001, 6001, 8, None, 9);
    window_score(methods, 6001, 8001, 10, None, 11);
    window_score(methods, 3001, 8001, 12, Some(13), 14);
    window_score(methods, 0, 2000, 15, Some(16), 17);

    // Post-event peak/bias/exposure use common support and are withheld below 95%.
    let mut post_common = [false; 5000];
    let mut common_count = 0usize;
    for i in 3001..8001 {
        let mut common = finite(at(0, i));
        for m in 0..methods {
            common &= finite(at(m + 1, i));
        }
        post_common[i - 3001] = common;
        if common {
            common_count += 1;
        }
    }
    if common_count as f64 / 5000.0 >= 0.95 {
        for m in 0..methods {
            let mut peak: f64 = 0.0;
            let mut sum = 0.0;
            let mut count = 0usize;
            let mut exposure = 0usize;
            let mut errors = [0.0f64; 5000];
            let mut valid = [false; 5000];
            for (k, i) in (3001..8001).enumerate() {
                if post_common[k] {
                    let e = at(m + 1, i) - at(0, i);
                    let ae = if e < 0.0 { -e } else { e };
                    errors[k] = e;
                    valid[k] = true;
                    count += 1;
                    sum += e;
                    if ae > peak {
                        peak = ae;
                    }
                    if ae > 0.5 + 1e-12 {
                        exposure += 1;
                    }
                }
            }
            unsafe {
                OUTPUT[18 * WIDTH + m] = peak * 1000.0;
                OUTPUT[19 * WIDTH + m] = sum / count as f64 * 1000.0;
                OUTPUT[20 * WIDTH + m] = samples_to_ms(exposure);
            }
            // First fully common 200-sample run in the ±0.1 Hz band.
            let mut run = 0usize;
            for k in 0..5000 {
                let e = errors[k];
                let ae = if e < 0.0 { -e } else { e };
                if valid[k] && ae <= 0.1 + 1e-12 {
                    run += 1;
                } else {
                    run = 0;
                }
                if run == 200 {
                    unsafe {
                        OUTPUT[21 * WIDTH + m] = samples_to_ms(3001 + k - 199 - 3000);
                    }
                    break;
                }
            }
        }
    }
    for m in 0..methods {
        for i in 0..N {
            if finite(at(m + 1, i)) {
                unsafe {
                    OUTPUT[22 * WIDTH + m] = samples_to_ms(i);
                }
                break;
            }
        }
    }
    1
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn flat_abi_and_basic_metrics() {
        unsafe {
            let input = core::ptr::addr_of_mut!(INPUT).cast::<f64>();
            for i in 0..INPUT_ROWS * N {
                input.add(i).write(f64::NAN);
            }
            for i in 0..N {
                input.add(i).write(60.0);
                input.add(N + i).write(60.001);
            }
        }
        assert_eq!(unsafe { score_compute(1) }, 1);
        unsafe {
            assert!((OUTPUT[2 * WIDTH] - 1.0).abs() < 1e-9);
            assert_eq!(OUTPUT[22 * WIDTH], 0.0);
            assert!(OUTPUT[23].is_nan());
        }
        // Leave two out-of-band samples before the first 200-sample dwell.
        unsafe {
            let method = core::ptr::addr_of_mut!(INPUT).cast::<f64>().add(N);
            for i in 0..3 {
                method.add(i).write(f64::NAN);
            }
            method.add(3001).write(60.2);
            method.add(3002).write(60.2);
            assert_eq!(score_compute(1), 1);
            assert_eq!(OUTPUT[21 * WIDTH], 0.3);
            assert_eq!(OUTPUT[22 * WIDTH], 0.3);
        }
        assert_eq!(unsafe { score_compute(18) }, 0);
    }
}

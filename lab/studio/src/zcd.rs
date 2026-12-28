//! Isolated port of the P03 `ZCDEstimator.step_vectorized` core.
//!
//! The caller provides the panel's 8001 voltage samples. This module does not
//! inspect or call the candidate ABI, and resets its ZCD state per record.

const N: usize = 8001;

static mut BUFFER: [f64; N * 2] = [0.0; N * 2];

/// Shared input/output storage: voltage[0..8001], frequency[8001..16002].
///
/// # Safety
/// Serialize all uses of the returned pointer with `zcd_estimate` and other
/// pointer accesses. The storage is process-global and mutable.
#[no_mangle]
pub unsafe extern "C" fn zcd_buffer() -> *mut f64 {
    core::ptr::addr_of_mut!(BUFFER).cast::<f64>()
}

/// Run one P03 ZCD record using its nominal frequency and uniform sample period.
///
/// Returns 1 on success and 0 for invalid parameters or non-finite input.
///
/// # Safety
/// The caller must initialize all 8001 voltage values and serialize this call
/// with every other access to the shared buffer and any other ZCD call.
#[no_mangle]
pub unsafe extern "C" fn zcd_estimate(nominal_f: f64, dt: f64) -> i32 {
    if !nominal_f.is_finite() || nominal_f <= 0.0 || !dt.is_finite() || dt <= 0.0 {
        return 0;
    }
    unsafe {
        let p = core::ptr::addr_of_mut!(BUFFER).cast::<f64>();
        for i in 0..N {
            if !(*p.add(i)).is_finite() {
                return 0;
            }
        }

        let mut previous = 0.0;
        let mut have_previous = false;
        let mut sample_idx = 0usize;
        let mut last_cross_t = -1.0;
        let mut last_f = nominal_f;
        for i in 0..N {
            let z = *p.add(i);
            if !have_previous {
                *p.add(N + i) = last_f;
                previous = z;
                have_previous = true;
                sample_idx = 1;
                continue;
            }

            if previous <= 0.0 && z > 0.0 {
                let dv = z - previous;
                if dv.abs() > 1e-15 {
                    let tau = (-previous / dv).clamp(0.0, 1.0);
                    let crossing = (sample_idx as f64 - 1.0 + tau) * dt;
                    if last_cross_t >= 0.0 {
                        let period = crossing - last_cross_t;
                        if period > 1e-12 {
                            last_f = 1.0 / period;
                        }
                    }
                    last_cross_t = crossing;
                }
            }
            *p.add(N + i) = last_f;
            previous = z;
            sample_idx += 1;
        }
    }
    1
}

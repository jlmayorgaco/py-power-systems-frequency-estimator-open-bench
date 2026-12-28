//! F01–F40 synthetic waveform generator, matching `panel_signals.generate`.
//! `signal_buffer` is three contiguous 8001-element f64 planes: input white
//! noise, output measured voltage, output regular frequency reference.

const N: usize = 8001;
const PI: f64 = 3.14159265358979323846264338327950288;
const FS: f64 = 10_000.0;
const EVENT: i32 = 3000;

#[cfg(target_arch = "wasm32")]
#[link(wasm_import_module = "env")]
extern "C" {
    fn sin(x: f64) -> f64;
    fn cos(x: f64) -> f64;
    fn exp(x: f64) -> f64;
}

#[inline]
fn s(x: f64) -> f64 {
    #[cfg(target_arch = "wasm32")]
    {
        unsafe { sin(x) }
    }
    #[cfg(not(target_arch = "wasm32"))]
    {
        x.sin()
    }
}
#[inline]
fn c(x: f64) -> f64 {
    #[cfg(target_arch = "wasm32")]
    {
        unsafe { cos(x) }
    }
    #[cfg(not(target_arch = "wasm32"))]
    {
        x.cos()
    }
}
#[inline]
fn e(x: f64) -> f64 {
    #[cfg(target_arch = "wasm32")]
    {
        unsafe { exp(x) }
    }
    #[cfg(not(target_arch = "wasm32"))]
    {
        x.exp()
    }
}

static mut BUFFER: [f64; N * 3] = [0.0; N * 3];

/// Get the shared input/output planes.
///
/// # Safety
/// The caller must serialize access to this pointer with every generator call
/// and every other buffer access. The returned pointer is process-global.
#[no_mangle]
pub unsafe extern "C" fn signal_buffer() -> *mut f64 {
    core::ptr::addr_of_mut!(BUFFER).cast::<f64>()
}

/// Generate one primary F case. IDs follow the F01…F40 order in panel_signals.
///
/// # Safety
/// The caller must initialize all 8001 input noise values and serialize this
/// call against any access to the shared buffer or another signal_generate call.
#[no_mangle]
pub unsafe extern "C" fn signal_generate(case_id: u32, phi: f64) -> i32 {
    if !(1..=40).contains(&case_id) || !phi.is_finite() {
        return 0;
    }
    unsafe {
        let p = core::ptr::addr_of_mut!(BUFFER).cast::<f64>();
        for i in 0..N {
            if !(*p.add(i)).is_finite() {
                return 0;
            }
        }
        for i in 0..N {
            let k = i as i32 - EVENT;
            let t = k as f64 / FS;
            let u = if t > 0.0 { t } else { 0.0 };
            let on = k >= 0;
            let (family, value, db) = spec(case_id);
            let slope = if family == 1 {
                value
            } else if family == 8 {
                -2.0
            } else {
                0.0
            };
            let mut reference = 60.0 + slope * u;
            let mut phase = phi + 2.0 * PI * (60.0 * t + 0.5 * slope * u * u);
            let mut amp = 1.0;
            let mut extra = 0.0;
            match family {
                2 => {
                    if on {
                        amp += value / 100.0;
                    }
                }
                3 => {
                    phase += 2.0 * PI * value * u;
                    if on {
                        reference += value;
                    }
                }
                4 => {
                    if on {
                        phase += value * PI / 180.0;
                    }
                }
                5 => {
                    if case_id != 18 {
                        amp += 0.1 * s(4.0 * PI * u);
                    }
                    if case_id != 17 {
                        phase += 0.1 * s(4.0 * PI * u);
                        if on {
                            reference += 0.2 * c(4.0 * PI * u);
                        }
                    }
                }
                6 => {
                    if on {
                        extra = value / 100.0 * (0.8 * s(3.0 * phase) + 0.6 * s(5.0 * phase));
                    }
                }
                7 => {
                    let w = 8.0 * PI;
                    let decay = e(-5.0 * u);
                    let real = decay * c(w * u);
                    let imag = decay * s(w * u);
                    let denom = 25.0 + w * w;
                    phase += 2.0 * PI * (((real - 1.0) * -5.0 + imag * w) / denom);
                    if on {
                        reference += real;
                    }
                }
                8 => {
                    let combined = matches!(case_id, 34 | 35 | 38);
                    if on && (combined || case_id == 36) {
                        phase += if case_id == 38 { -PI / 4.0 } else { PI / 4.0 };
                    }
                    if on && (combined || matches!(case_id, 37 | 39)) {
                        amp = 0.75;
                    }
                    if on && (combined || matches!(case_id, 37 | 40)) {
                        extra = 0.15 * e(-u / 0.03);
                    }
                }
                9 => {
                    if on {
                        extra = 0.10 * s(2.0 * PI * value * u);
                    }
                }
                _ => {}
            }
            let clean = amp * s(phase) + extra;
            let noise_scale = match db as u32 {
                20 => 0.07071067811865475,
                30 => 0.022360679774997897,
                40 => 0.007071067811865475,
                50 => 0.00223606797749979,
                60 => 0.0007071067811865475,
                _ => return 0,
            };
            let measured = clean + noise_scale * *p.add(i);
            *p.add(N + i) = measured;
            *p.add(2 * N + i) = reference;
        }
    }
    1
}

// family: ramp=1, magnitude=2, step=3, phase=4, modulation=5,
// harmonics=6, ringdown=7, composite=8, interference=9.
fn spec(id: u32) -> (u8, f64, f64) {
    match id {
        1 => (1, -2.0, 50.0),
        2 => (1, 0.25, 50.0),
        3 => (1, 0.5, 50.0),
        4 => (1, 1.0, 50.0),
        5 => (1, 2.0, 50.0),
        6 => (1, 5.0, 50.0),
        7 => (1, 10.0, 50.0),
        8 => (1, 15.0, 50.0),
        9 => (1, 20.0, 50.0),
        10 => (2, -10.0, 50.0),
        11 => (2, 1.0, 50.0),
        12 => (2, 5.0, 50.0),
        13 => (2, 10.0, 50.0),
        14 => (2, 15.0, 50.0),
        15 => (2, 25.0, 50.0),
        16 => (2, 50.0, 50.0),
        17 => (5, 0.0, 50.0),
        18 => (5, 0.0, 50.0),
        19 => (5, 0.0, 50.0),
        20 => (4, 20.0, 50.0),
        21 => (4, 60.0, 50.0),
        22 => (4, -60.0, 50.0),
        23 => (6, 2.0, 50.0),
        24 => (6, 6.0, 50.0),
        25 => (6, 12.0, 50.0),
        26 => (7, 60.0, 60.0),
        27 => (7, 50.0, 50.0),
        28 => (7, 40.0, 40.0),
        29 => (7, 30.0, 30.0),
        30 => (7, 20.0, 20.0),
        31 => (3, 1.0, 50.0),
        32 => (0, 0.0, 50.0),
        33 => (9, 30.0, 50.0),
        34 => (8, 0.0, 50.0),
        35 => (8, 0.0, 30.0),
        36 => (8, 0.0, 50.0),
        37 => (8, 0.0, 50.0),
        38 => (8, 0.0, 50.0),
        39 => (8, 0.0, 50.0),
        40 => (8, 0.0, 50.0),
        _ => (0, 0.0, 50.0),
    }
}

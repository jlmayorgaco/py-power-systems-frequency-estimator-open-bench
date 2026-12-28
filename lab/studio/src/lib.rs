//! Local study controls and the sample clock. No filesystem or network imports.
#![cfg_attr(target_arch = "wasm32", no_std)]

mod queue;
mod scores;
mod signals;
mod zcd;

#[cfg(target_arch = "wasm32")]
#[panic_handler]
fn panic(_: &core::panic::PanicInfo) -> ! {
    core::arch::wasm32::unreachable()
}

const EDITOR: &str = include_str!("../editor.html");
const EXAMPLES: [&str; 3] = [
    include_str!("../method.rs"),
    include_str!("../../../native/tutorial242.cpp"),
    include_str!("../method.py"),
];

#[no_mangle]
pub extern "C" fn view(index: u32) -> *const u8 {
    content(index).as_ptr()
}

#[no_mangle]
pub extern "C" fn length(index: u32) -> usize {
    content(index).len()
}

fn content(index: u32) -> &'static str {
    match index {
        0 => EDITOR,
        1..=3 => EXAMPLES[index as usize - 1],
        _ => "",
    }
}

/// Reject unknown plans and return the exact number of paired evaluations.
#[no_mangle]
pub extern "C" fn evaluations(conditions: u32, blocks: u32, methods: u32) -> u32 {
    match (conditions, blocks, methods) {
        (1 | 40, 1 | 10 | 60, 16 | 17) => conditions * blocks * methods,
        _ => 0,
    }
}

/// Count only finite reports. The post-event window excludes sample 3000.
fn process(mut step: impl FnMut(usize, f64) -> f64) -> i32 {
    let mut valid = 0;
    for i in 0..=8000 {
        let hz = step(i, i as f64 / 10_000.0);
        if hz.is_nan() {
            continue;
        }
        if !(-1e6..=1e6).contains(&hz) {
            return -1;
        }
        if i > 3000 {
            valid += 1;
        }
    }
    valid
}

// Only trusted host glue sees the sample index. The guest ABI gets (voltage, time).
#[cfg(target_arch = "wasm32")]
extern "C" {
    fn sample(i: u32, seconds: f64) -> f64;
}

#[cfg(target_arch = "wasm32")]
#[no_mangle]
pub extern "C" fn evaluate() -> i32 {
    // The bridge owns one bounded block and exists only for this worker.
    process(|i, seconds| unsafe { sample(i as u32, seconds) })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn counts_and_window_boundaries() {
        assert_eq!(evaluations(40, 60, 17), 40800);
        assert_eq!(evaluations(40, 60, 16), 38400);
        assert_eq!(evaluations(40, 61, 17), 0);
        assert_eq!(evaluations(1, 10, 0), 0);
        assert_eq!(length(4), 0);
        let n = process(|i, t| {
            assert_eq!(t, (i as f64) / 10000.0);
            if i == 3000 || i == 8000 {
                60.0
            } else {
                f64::NAN
            }
        });
        assert_eq!(n, 1);
        assert_eq!(process(|_, _| 60.0), 5000);
        assert_eq!(process(|_, _| f64::NAN), 0);
        assert_eq!(process(|_, _| -1_000_001.0), -1);
        assert_eq!(process(|_, _| f64::INFINITY), -1);
    }
}

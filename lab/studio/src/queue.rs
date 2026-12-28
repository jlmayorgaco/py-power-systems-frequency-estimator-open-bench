//! Linear, allocation-free scheduler for the browser study.
//!
//! Work indices follow `studies.js`: condition-major, then block-major. The
//! exported ABI has one mutable queue per Wasm instance and is intended for a
//! single main-thread owner.

const MAX_JOBS: usize = 40 * 60;
const PENDING: u8 = 0;
const RESERVED: u8 = 1;
const COMPLETE: u8 = 2;

static mut STATES: [u8; MAX_JOBS] = [PENDING; MAX_JOBS];
static mut CURSOR: u32 = 0;
static mut DONE: u32 = 0;
static mut TOTAL: u32 = 0;
static mut CANCELLED: bool = false;

/// Configure one condition and 1, 10, or 60 blocks, or all 40 conditions with
/// 1, 10, or 60 blocks. Returns total work, or 0 for any other request.
///
/// # Safety
/// All queue calls must be serialized on the owning Wasm instance. This
/// function resets the global queue and must not overlap any other queue call.
#[no_mangle]
pub unsafe extern "C" fn queue_reset(cases: u32, blocks: u32) -> u32 {
    if !(cases == 1 || cases == 40) || !(blocks == 1 || blocks == 10 || blocks == 60) {
        unsafe {
            TOTAL = 0;
            DONE = 0;
            CANCELLED = true
        };
        return 0;
    }
    let total = (cases * blocks) as usize;
    let states = core::ptr::addr_of_mut!(STATES).cast::<u8>();
    for i in 0..total {
        // SAFETY: caller serializes access; states points to the fixed global array.
        unsafe { states.add(i).write(PENDING) };
    }
    // SAFETY: caller serializes all accesses to these queue globals.
    unsafe {
        CURSOR = 0;
        DONE = 0;
        TOTAL = total as u32;
        CANCELLED = false;
    }
    total as u32
}

/// Mark a valid linear work index as restored or finished. Repeated completion
/// is idempotent. Returns 1 for a valid index and 0 otherwise.
///
/// # Safety
/// All queue calls must be serialized on the owning Wasm instance.
#[no_mangle]
pub unsafe extern "C" fn queue_complete(index: u32) -> i32 {
    // SAFETY: caller serializes all accesses to queue state.
    let total = unsafe { TOTAL };
    if index >= total || unsafe { CANCELLED } {
        return 0;
    }
    let states = core::ptr::addr_of_mut!(STATES).cast::<u8>();
    // SAFETY: index is below TOTAL, which queue_reset bounds by MAX_JOBS.
    unsafe {
        let job = states.add(index as usize);
        if job.read() != COMPLETE {
            job.write(COMPLETE);
            DONE += 1;
        }
    }
    1
}

/// Reserve and return the next incomplete linear index, or -1 when all work is
/// reserved/completed or cancellation has been requested.
///
/// # Safety
/// All queue calls must be serialized on the owning Wasm instance.
#[no_mangle]
pub unsafe extern "C" fn queue_next() -> i32 {
    // SAFETY: caller serializes all accesses to queue state.
    if unsafe { CANCELLED } {
        return -1;
    }
    // SAFETY: caller serializes all accesses to queue state.
    let total = unsafe { TOTAL } as usize;
    let states = core::ptr::addr_of_mut!(STATES).cast::<u8>();
    for index in unsafe { CURSOR } as usize..total {
        unsafe { CURSOR += 1 };
        // SAFETY: index is below bounded TOTAL, and access is serialized.
        if unsafe { states.add(index).read() } == PENDING {
            // SAFETY: same bounded pointer; reservation is serialized.
            unsafe { states.add(index).write(RESERVED) };
            return index as i32;
        }
    }
    -1
}

/// Stop future reservations until the next successful reset.
///
/// # Safety
/// All queue calls must be serialized on the owning Wasm instance.
#[no_mangle]
pub unsafe extern "C" fn queue_cancel() {
    // SAFETY: caller serializes all accesses to queue state.
    unsafe { CANCELLED = true };
}

/// Return the number of distinct completed/restored indices.
///
/// # Safety
/// All queue calls must be serialized on the owning Wasm instance.
#[no_mangle]
pub unsafe extern "C" fn queue_done() -> u32 {
    // SAFETY: the main thread owns this instance.
    unsafe { DONE }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn validates_limits_and_linear_order() {
        unsafe {
            assert_eq!(queue_reset(0, 1), 0);
            assert_eq!(queue_reset(2, 1), 0);
            assert_eq!(queue_reset(1, 0), 0);
            assert_eq!(queue_reset(1, 2), 0);
            assert_eq!(queue_reset(40, 60), 2400);
            assert_eq!(queue_done(), 0);
            assert_eq!(queue_next(), 0);
            assert_eq!(queue_next(), 1);
            assert_eq!(queue_next(), 2);

            // Restored indices are skipped; completion is idempotent.
            assert_eq!(queue_complete(5), 1);
            assert_eq!(queue_complete(5), 1);
            assert_eq!(queue_done(), 1);
            assert_eq!(queue_reset(1, 10), 10);
            assert_eq!(queue_next(), 0);
            assert_eq!(queue_next(), 1);
            assert_eq!(queue_complete(1), 1);
            assert_eq!(queue_done(), 1);
            assert_eq!(queue_next(), 2);
            assert_eq!(queue_complete(10), 0);

            // Cancel blocks subsequent reservations until reset.
            queue_cancel();
            assert_eq!(queue_next(), -1);
            assert_eq!(queue_complete(0), 0);
            assert_eq!(queue_reset(1, 1), 1);
            assert_eq!(queue_next(), 0);
            assert_eq!(queue_next(), -1);
            assert_eq!(queue_complete(0), 1);
            assert_eq!(queue_done(), 1);
            assert_eq!(queue_next(), -1);

            assert_eq!(queue_reset(1, 60), 60);
            for index in 0..60 {
                assert_eq!(queue_next(), index as i32);
                assert_eq!(queue_complete(index), 1);
            }
            assert_eq!(queue_next(), -1);
            assert_eq!(queue_done(), 60);
            assert_eq!(queue_complete(60), 0);
        }
    }
}

"""One instance per record. Times are seconds, outputs are Hz."""

from math import nan


def reset():
    global previous, last, crossing, hz
    previous = last = crossing = hz = nan


def step(v, t):
    global previous, last, crossing, hz
    if previous <= 0 < v:
        instant = t - (1 - (-previous / (v - previous))) * (t - last)
        if instant > crossing:
            hz = 1 / (instant - crossing)
        crossing = instant
    previous, last = v, t
    return hz

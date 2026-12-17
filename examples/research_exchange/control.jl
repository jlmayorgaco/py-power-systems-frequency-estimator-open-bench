# Independent rising-crossing control. Input and output filenames are positional.
using SHA
lines = readlines(ARGS[1])
lines[1] == "time_s,voltage_pu" || error("header")
open(ARGS[2], "w") do io
    previous = nothing
    crossing = nothing
    frequency = nothing
    println(io, "ofb-exchange-v1,", bytes2hex(open(sha256, ARGS[1])))
    println(io, "time_s,frequency_hz,valid")
    for (j, line) in enumerate(lines[2:end])
        fields = split(line, ',')
        t, v = parse.(Float64, fields)
        if previous !== nothing
            pt, pv = previous
            if pv <= 0 < v
                current = pt + (-pv / (v - pv)) * (t - pt)
                if crossing !== nothing
                    frequency = 1 / (current - crossing)
                end
                crossing = current
            end
        end
        previous = (t, v)
        valid = frequency !== nothing && (j - 1) % 97 != 0
        value = valid ? string(frequency) : ""
        println(io, fields[1], ",", value, ",", valid ? "1" : "0")
    end
end

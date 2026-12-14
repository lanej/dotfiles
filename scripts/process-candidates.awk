# Emit display text, preview PID and the original ps row as tab-separated fields.
# A ps snapshot is finite. Fit the two comparison columns to the actual records.
{
    rows[NR] = $0
    if (length($2) > pid_width) pid_width = length($2)
    if (length($1) > owner_width) owner_width = length($1)
}
END {
    for (row = 1; row <= NR; row++) {
        $0 = rows[row]
        invocation = $0
        for (field = 1; field <= 10; field++)
            sub(/^[[:blank:]]*[^[:blank:]]+[[:blank:]]+/, "", invocation)
        gsub(/\t/, " ", invocation)
        printf "%*s  %-*s  %s\t%s\t%s\n", pid_width, $2, owner_width, $1, invocation, $2, $0
    }
}

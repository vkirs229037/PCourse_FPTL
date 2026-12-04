param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]] $Rest
)

& python "$PSScriptRoot\course_fptl.py" @Rest
exit $LASTEXITCODE

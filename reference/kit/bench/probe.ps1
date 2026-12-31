# Read-only. Does not enumerate account names, network addresses, device IDs or file names.
$ErrorActionPreference = "Stop"
$os = Get-CimInstance Win32_OperatingSystem
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$disks = @(Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3" | ForEach-Object {
    [ordered]@{drive=$_.DeviceID; freeGiB=[math]::Round($_.FreeSpace / 1GB,1)}
})
$smi = Get-Command nvidia-smi.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
$gpu = if ($smi) { & $smi.Source --query-gpu=name,driver_version,memory.total,memory.free --format=csv,noheader } else { 'nvidia-smi unavailable' }
[ordered]@{
    os=$os.Caption; build=$os.BuildNumber; cpu=$cpu.Name; physicalCores=$cpu.NumberOfCores
    logicalCores=$cpu.NumberOfLogicalProcessors
    totalGiB=[math]::Round($os.TotalVisibleMemorySize / 1MB,1)
    availableGiB=[math]::Round($os.FreePhysicalMemory / 1MB,1)
    graphics=@(Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name)
    nvidia=$gpu; disks=$disks
    tools=@('nvcc.exe','wsl.exe','docker.exe','llama-server.exe','python.exe' | ForEach-Object {
        [ordered]@{tool=$_; onPath=[bool](Get-Command $_ -CommandType Application -ErrorAction SilentlyContinue)}
    })
} | ConvertTo-Json -Depth 5

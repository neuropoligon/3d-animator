# Movements by a description («Персонаж → Анимации → По описанию»): NVIDIA's Kimodo run by kimodo.cpp on the graphics card
# (Vulkan, any card with ~3 GB free) and a small language model on the processor that puts a phrase of any language into
# the model's English. Into <engines' folder>\kimodo and <engines' folder>\llama.cpp; ~14 GB, about 20 min + the downloads.
# Needs: the VS 2022 C++ build tools and the sf3d env (sf3d-install.ps1). Run again to finish a broken download.
#   kimodo.cpp-windows  Apache-2.0, pinned to the commit tested on the RTX 4060 Laptop (2026-12-29)
#   Kimodo-SOMA-RP      NVIDIA Open Model License (commercial use allowed); its text encoder is built on Meta Llama 3
#                       (Meta Llama 3 Community License)
#   llama.cpp           MIT; Gemma 4 E4B: Apache-2.0 (skipped when a llama-server and a model are already here)
param([switch] $NoTranslator)
$ErrorActionPreference = 'Continue'   # git, conda and cmake write progress to stderr; exit codes are checked below
. (Join-Path $PSScriptRoot 'tool\install\common.ps1')
$P = Get-Sf3dPaths
Set-Sf3dEnv $P
$ProgressPreference = 'SilentlyContinue'
$root = Join-Path $P.Deps 'kimodo'
$src = Join-Path $root 'kimodo.cpp-windows'
$vk = Join-Path $P.Deps 'envs\vkbuild'
$commit = '1c2a8614e6254285273a9226de6898dc0849cd5b'
if (-not (Test-Path $P.Sf3dPy)) { throw 'the sf3d env is not installed: run sf3d-install.ps1 first' }

# a download from GitHub that breaks off (a reset connection) is tried again
function Invoke-Again([string] $What, [scriptblock] $Do) {
    foreach ($n in 1..5) {
        & $Do
        if ($LASTEXITCODE -eq 0) { return }
        if ($n -lt 5) { Write-Output "$What broke off, again ($n)"; Start-Sleep -Seconds (10 * $n) }
    }
    throw "$What failed: see the lines above, then run this again"
}

# ---- the program
if (-not ((Test-Path "$src\build\kmd-encode.exe") -and (Test-Path "$src\build\kmd-sample-embedding.exe"))) {
    $vcvars = Find-VcVars
    if (-not $vcvars) { throw 'Visual Studio 2022 C++ build tools not found' }
    $conda = Find-Conda
    if (-not $conda) { throw 'conda not found' }
    New-Item -ItemType Directory -Force $root | Out-Null
    if (-not (Test-Path "$src\.git")) { git init -q $src; git -C $src remote add origin https://github.com/TheLocalLab/kimodo.cpp-windows.git }
    Invoke-Again 'the program' { git -C $src fetch --depth 1 origin $commit }
    git -C $src -c advice.detachedHead=false checkout --force $commit
    if ($LASTEXITCODE -ne 0) { throw "could not check out $commit" }
    Invoke-Again 'ggml' { git -C $src submodule update --init --depth 1 }
    if (-not (Test-Path "$vk\Library\bin\glslc.exe")) {   # Vulkan's headers, loader and shader compiler: no SDK installer
        Invoke-Native 'conda create' { & $conda create -y -q -p $vk --override-channels -c conda-forge shaderc=2026.5 libvulkan-headers=1.4.370.0 libvulkan-loader=1.4.370.0 spirv-headers=1.4.370.0 ninja }
    }
    $lib = "$vk\Library"; $fw = $lib.Replace('\', '/')
    $bat = Join-Path $root 'build_vulkan.bat'
    @"
@echo off
call "$vcvars" >nul || exit /b 1
set "VULKAN_SDK=$lib"
set "PATH=$lib\bin;%PATH%"
cd /d "$src"
cmake -B build -G Ninja -DCMAKE_MAKE_PROGRAM="$fw/bin/ninja.exe" -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF -DKIMODO_BUILD_TESTS=OFF -DCMAKE_PREFIX_PATH="$fw" -DVulkan_INCLUDE_DIR="$fw/include" -DVulkan_LIBRARY="$fw/lib/vulkan-1.lib" -DVulkan_GLSLC_EXECUTABLE="$fw/bin/glslc.exe" || exit /b 2
"$lib\bin\ninja.exe" -C build -j 4 kmd-encode kmd-sample-embedding || exit /b 3
"@ | Set-Content -Encoding ascii $bat
    (Get-Process -Id $PID).PriorityClass = 'BelowNormal'   # (the shaders take every core: the other programs go first)
    cmd.exe /c "`"$bat`""
    if ($LASTEXITCODE -ne 0) {
        # a shader source cut short (seen when the memory ran out) counts as made and fails every later build: make it again
        $cut = @(Get-ChildItem "$src\build\ggml\src\ggml-vulkan" -Filter *.comp.cpp -ErrorAction SilentlyContinue | Where-Object {
            $s = [IO.File]::OpenRead($_.FullName); $n = [int] [Math]::Min(16, $s.Length); $b = New-Object byte[] $n
            [void] $s.Seek(-$n, 'End'); [void] $s.Read($b, 0, $n); $s.Close()
            -not [Text.Encoding]::ASCII.GetString($b).TrimEnd().EndsWith('};') })
        Write-Output "the build broke off, once more ($($cut.Count) sources cut short)"
        $cut | Remove-Item -Force
        cmd.exe /c "`"$bat`""
    }
    if ($LASTEXITCODE -ne 0) { throw "build failed ($LASTEXITCODE), see the output above" }
}

# ---- the weights (public, no token)
if (-not ((Test-Path "$src\models\kimodo-soma-rp-v1.1-f32.gguf") -and (Test-Path "$src\Llama-3-Kimodo-Q8_0.gguf") -and (Test-Path "$src\tokenizer.gguf"))) {
    Invoke-Native 'the weights' { & $P.Sf3dPy "$src\scripts\download_gguf_weights.py" --model soma-rp-v1.1 --output $src }
}

# ---- the translator of the phrases
function Get-Checked([string] $Url, [string] $To, [string] $Sha) {
    if (Test-Path $To) { return }
    $part = "$To.part"
    Write-Output "downloading $(Split-Path -Leaf $To)"
    & curl.exe -L --fail --retry 5 -C - -o $part $Url
    if ($LASTEXITCODE -ne 0) { throw "download failed: $Url" }
    if ((Get-FileHash $part -Algorithm SHA256).Hash -ne $Sha) { Remove-Item -LiteralPath $part -Force; throw "$Url is damaged: run this again" }
    Move-Item -LiteralPath $part $To
}
if (-not $NoTranslator) {
    $have = & $P.Sf3dPy -c "import sys; sys.path.insert(0, sys.argv[1]); import sf3d_paths as p; print(p.get('llama_server_exe') or '-'); print(p.get('llm_model') or '-')" $P.Tool
    $ll = Join-Path $P.Deps 'llama.cpp'
    New-Item -ItemType Directory -Force "$ll\models" | Out-Null
    if ($have[0] -eq '-') {
        $zip = Join-Path $P.Tmp 'llama-b13101-bin-win-cpu-x64.zip'
        Get-Checked 'https://github.com/ggml-org/llama.cpp/releases/download/b13101/llama-b13101-bin-win-cpu-x64.zip' $zip 'f53384e7015b1936c7c36703b895dff22c3d1bb43f6437ee54e95d29204e3cfc'
        Expand-Archive -LiteralPath $zip -DestinationPath "$ll\llama-b13101-cpu" -Force
        Remove-Item -LiteralPath $zip -Force
    }
    if ($have[1] -eq '-') {
        Get-Checked 'https://huggingface.co/unsloth/gemma-4-E4B-it-GGUF/resolve/bfc15c382204943c3a8fff0c750b94ae2364d7a3/gemma-4-E4B-it-Q4_K_M.gguf' "$ll\models\gemma-4-E4B-it-Q4_K_M.gguf" '85a896a047553e842f25297ee5b031d64ff30147d9c4af17b1e4b394cd1fab87'
    }
}
Write-Output "INSTALL_DONE $src"
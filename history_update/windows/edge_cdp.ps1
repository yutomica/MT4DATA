param(
  [ValidateSet("start","list","command")][string]$Action = "list",
  [string]$ProfilePath,
  [int]$Port = 19324,
  [string]$RequestFile,
  [string]$TargetId
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
if ($Port -lt 1024 -or $Port -gt 65535) { throw "Invalid port" }
if ($Action -eq "start") {
  if (-not $ProfilePath) { throw "Dedicated ProfilePath is required" }
  $edge = "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
  if (-not (Test-Path -LiteralPath $edge)) { throw "Edge executable missing" }
  $listener = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
  if ($listener) { throw "Port already in use; inspect the existing session first" }
  $profile = [IO.Path]::GetFullPath($ProfilePath)
  New-Item -ItemType Directory -Force -Path $profile | Out-Null
  Start-Process -FilePath $edge -ArgumentList @("--remote-debugging-port=$Port", "--remote-debugging-address=127.0.0.1", "--user-data-dir=`"$profile`"", "--no-first-run", "--no-default-browser-check", "https://www.fxtrade.co.jp/mt4-chartdata/")
  @{status="started"; port=$Port} | ConvertTo-Json -Compress
  exit
}
$pages = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/json/list" -TimeoutSec 10
if ($Action -eq "list") {
  @($pages | Where-Object {$_.type -eq "page" -and $_.url -match "^https://([a-z0-9-]+\.)?fxtrade\.co\.jp/"} | ForEach-Object {
    $u = [Uri]$_.url
    @{id=$_.id; origin=$u.GetLeftPart([UriPartial]::Authority); path=$u.AbsolutePath}
  }) | ConvertTo-Json -Compress
  exit
}
$request = Get-Content -LiteralPath $RequestFile -Raw -Encoding UTF8 | ConvertFrom-Json
if ($request.method -notin @("Runtime.evaluate", "Page.navigate", "Browser.setDownloadBehavior", "Page.captureScreenshot", "FXTF.download")) { throw "Unsupported CDP method" }
$page = @($pages | Where-Object {$_.id -eq $TargetId -and $_.type -eq "page"})
if ($page.Count -ne 1) { throw "Target not found" }
$uri = [Uri]$page[0].url
if ($uri.Scheme -ne "https" -or ($uri.Host -ne "fxtrade.co.jp" -and -not $uri.Host.EndsWith(".fxtrade.co.jp"))) { throw "Target is outside FXTF" }
$socket = New-Object Net.WebSockets.ClientWebSocket
$cancel = New-Object Threading.CancellationTokenSource
$cancel.CancelAfter(900000)
[void]$socket.ConnectAsync([Uri]$page[0].webSocketDebuggerUrl, $cancel.Token).GetAwaiter().GetResult()
$download = $request.method -eq "FXTF.download"
if ($download) {
  if ($request.params.symbol -notin @("USDJPY","EURJPY","EURUSD")) { throw "Unsupported symbol" }
  if (-not [IO.Path]::IsPathRooted($request.params.downloadPath)) { throw "Absolute download path required" }
  $first = @{method="Browser.setDownloadBehavior"; params=@{behavior="allow"; downloadPath=$request.params.downloadPath; eventsEnabled=$true}}
} else { $first=$request }
$payload = @{id=1; method=$first.method; params=$first.params} | ConvertTo-Json -Depth 30 -Compress
$bytes = [Text.Encoding]::UTF8.GetBytes($payload)
[void]$socket.SendAsync([ArraySegment[byte]]::new($bytes), [Net.WebSockets.WebSocketMessageType]::Text, $true, $cancel.Token).GetAwaiter().GetResult()
$buffer = New-Object byte[] 65536
while ($true) {
  $stream = New-Object IO.MemoryStream
  do {
    $received = $socket.ReceiveAsync([ArraySegment[byte]]::new($buffer), $cancel.Token).GetAwaiter().GetResult()
    if ($received.MessageType -eq [Net.WebSockets.WebSocketMessageType]::Close) { throw "Browser connection closed" }
    $stream.Write($buffer, 0, $received.Count)
  } until ($received.EndOfMessage)
  $text = [Text.Encoding]::UTF8.GetString($stream.ToArray())
  $stream.Dispose()
  $message = $text | ConvertFrom-Json
  if ($message.error) { throw ($message.error | ConvertTo-Json -Compress) }
  if ($download -and $message.id -eq 1) {
    $symbol = $request.params.symbol
    $expr = "(()=>{if(location.pathname!=='/portal/link/currency')throw Error('Chart page required');const a=Array.from(document.querySelectorAll('a')).filter(a=>a.textContent.trim()==='$symbol');if(a.length!==1)throw Error('Symbol link ambiguous');a[0].click();return 'clicked';})()"
    $payload = @{id=2;method="Runtime.evaluate";params=@{expression=$expr;returnByValue=$true;userGesture=$true}} | ConvertTo-Json -Depth 10 -Compress
    $bytes = [Text.Encoding]::UTF8.GetBytes($payload)
    [void]$socket.SendAsync([ArraySegment[byte]]::new($bytes),[Net.WebSockets.WebSocketMessageType]::Text,$true,$cancel.Token).GetAwaiter().GetResult()
  } elseif ($download -and $message.id -eq 2 -and $message.result.exceptionDetails) {
    throw "Download click failed"
  } elseif ($download -and $message.method -eq "Browser.downloadWillBegin") {
    $downloadGuid=$message.params.guid
    $filename=$message.params.suggestedFilename
  } elseif ($download -and $message.method -eq "Browser.downloadProgress" -and $message.params.guid -eq $downloadGuid) {
    if ($message.params.state -eq "canceled") { throw "Download canceled" }
    if ($message.params.state -eq "completed") {
      @{status="completed";filename=$filename;bytes=$message.params.receivedBytes} | ConvertTo-Json -Compress
      break
    }
  } elseif (-not $download -and $message.id -eq 1) {
    $message.result | ConvertTo-Json -Depth 30 -Compress
    break
  }
}
$socket.Dispose()
$cancel.Dispose()

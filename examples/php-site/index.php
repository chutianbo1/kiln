<?php
$visits = (int) @file_get_contents(__DIR__ . '/.visits') + 1;
file_put_contents(__DIR__ . '/.visits', (string) $visits);
?>
<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>php-site</title>
<style>
  body { margin:0; min-height:100vh; display:grid; place-items:center; color-scheme:dark;
         font-family:-apple-system,"Segoe UI","PingFang SC",sans-serif;
         background:radial-gradient(1000px 500px at 30% 0%,#4c1d95,#0b1020 60%); color:#e5e7eb; }
  .card { padding:40px 34px; border-radius:22px; text-align:center;
          background:rgba(255,255,255,.07); backdrop-filter:blur(20px);
          border:1px solid rgba(255,255,255,.14); }
  h1 { margin:0 0 10px; font-size:24px; }
  p { color:#9aa4b2; font-size:14px; }
  b { color:#a5b4fc; font-size:34px; }
</style>
</head>
<body>
  <div class="card">
    <h1>php-site</h1>
    <p>PHP <?= PHP_VERSION ?> · 这是第 <b><?= $visits ?></b> 次访问</p>
    <p>由 Kiln 用 php -S 起服务，改 index.php 后 <code>kiln build</code></p>
  </div>
</body>
</html>

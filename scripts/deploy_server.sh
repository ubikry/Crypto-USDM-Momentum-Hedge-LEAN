#!/usr/bin/env bash
set -euo pipefail

echo "scripts/deploy_server.sh is deprecated after the PostgreSQL migration." >&2
echo "Use docker compose instead: POSTGRES_PASSWORD='<password>' docker compose up -d --build postgres dashboard runtime" >&2
exit 1

HOST="${HOST:-72.60.104.97}"
SSH_PORT="${SSH_PORT:-22}"
SSH_USER="${SSH_USER:-root}"
SSH_KEY="${SSH_KEY:-$HOME/.ssh/crm_hedge_deploy_ed25519}"
APP_DIR="${APP_DIR:-/opt/crypto-relative-momentum-hedge}"
IMAGE="${IMAGE:-registry.cn-hangzhou.aliyuncs.com/ubikry/crypto-relative-momentum-hedge:0.1.8-20260605}"
REPORT_PORT="${REPORT_PORT:-5002}"
INITIAL_CASH="${INITIAL_CASH:-2000}"
POLL_SECONDS="${POLL_SECONDS:-60}"
PROXY="${PROXY:-}"
PROXY_ARG="${PROXY:-__none__}"
SKIP_PULL="${SKIP_PULL:-false}"

ssh -i "${SSH_KEY}" -p "${SSH_PORT}" "${SSH_USER}@${HOST}" bash -s -- \
  "${APP_DIR}" "${IMAGE}" "${REPORT_PORT}" "${INITIAL_CASH}" "${POLL_SECONDS}" "${PROXY_ARG}" "${SKIP_PULL}" <<'REMOTE'
set -euo pipefail

APP_DIR="$1"
IMAGE="$2"
REPORT_PORT="$3"
INITIAL_CASH="$4"
POLL_SECONDS="$5"
PROXY="${6:-}"
if [[ "${PROXY}" == "__none__" ]]; then
  PROXY=""
fi
SKIP_PULL="${7:-false}"

mkdir -p "${APP_DIR}/data" "${APP_DIR}/reports" "${APP_DIR}/bin"

cat > "${APP_DIR}/reports/index.html" <<'HTML'
<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>币安强弱币多空对冲策略报告</title>
  <style>
    :root {
      color-scheme: light;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      background: #f6f7f9;
      color: #1f2933;
    }
    body {
      margin: 0;
      padding: 40px 20px;
    }
    main {
      max-width: 880px;
      margin: 0 auto;
    }
    h1 {
      margin: 0 0 8px;
      font-size: 28px;
      line-height: 1.25;
    }
    p {
      margin: 0 0 24px;
      color: #52606d;
      line-height: 1.7;
    }
    section {
      margin-top: 20px;
      padding: 20px;
      border: 1px solid #d9e2ec;
      border-radius: 8px;
      background: #fff;
    }
    h2 {
      margin: 0 0 12px;
      font-size: 18px;
    }
    a {
      display: block;
      padding: 12px 0;
      color: #0b5cad;
      text-decoration: none;
      border-top: 1px solid #edf2f7;
    }
    a:first-of-type {
      border-top: 0;
    }
    a:hover {
      text-decoration: underline;
    }
    small {
      color: #7b8794;
    }
  </style>
</head>
<body>
  <main>
    <h1>币安强弱币多空对冲策略报告</h1>
    <p>这是影子盘和数据自检输出目录。当前服务是静态报告服务，不是真实交易服务。</p>
    <section>
      <h2>报告入口</h2>
      <a href="/fixed_version_shadow/">固定策略影子盘报告 <small>生成后可访问</small></a>
      <a href="/v1_point_in_time_market_cap_coincodex_historical_universe/">点时市值筛选研究报告</a>
      <a href="/binance_data_downloader/">Binance 数据下载报告</a>
    </section>
  </main>
</body>
</html>
HTML

cat > "${APP_DIR}/bin/run-shadow.sh" <<EOF
#!/usr/bin/env bash
set -euo pipefail
PROXY="\${PROXY:-}"
POLL_SECONDS="\${POLL_SECONDS:-${POLL_SECONDS}}"
shadow_args=(
  --report-dir /app/reports/fixed_version_shadow
  --initial-cash "${INITIAL_CASH}"
  --bootstrap-data
  --loop
  --poll-seconds "\${POLL_SECONDS}"
)
if [[ -n "\${PROXY}" ]]; then
  shadow_args+=(--proxy "\${PROXY}")
fi
docker run --rm \\
  --pull=never \\
  --name crm-hedge-shadow-run \\
  -v "${APP_DIR}/data:/app/data" \\
  -v "${APP_DIR}/reports:/app/reports" \\
  "${IMAGE}" \\
  "\${shadow_args[@]}"
EOF
chmod +x "${APP_DIR}/bin/run-shadow.sh"

if docker image inspect "${IMAGE}" >/dev/null 2>&1; then
  echo "服务器本地镜像已存在，跳过拉取：${IMAGE}"
elif [[ "${SKIP_PULL}" != "true" && "${SKIP_PULL}" != "1" ]]; then
  docker pull "${IMAGE}"
else
  echo "已设置 SKIP_PULL，跳过拉取：${IMAGE}"
fi

docker rm -f crm-hedge-reports >/dev/null 2>&1 || true
docker run -d \
  --pull=never \
  --name crm-hedge-reports \
  --restart unless-stopped \
  -p "${REPORT_PORT}:5002" \
  -v "${APP_DIR}/reports:/app/reports" \
  --entrypoint python \
  "${IMAGE}" \
  -m crm_live.dashboard_server \
  --host 0.0.0.0 \
  --port 5002 \
  --report-dir /app/reports/fixed_version_shadow

docker rm -f crm-hedge-shadow-bootstrap >/dev/null 2>&1 || true
shadow_args=(
  --report-dir /app/reports/fixed_version_shadow
  --initial-cash "${INITIAL_CASH}"
  --bootstrap-data
  --loop
  --poll-seconds "${POLL_SECONDS}"
)
if [[ -n "${PROXY}" ]]; then
  shadow_args+=(--proxy "${PROXY}")
fi
docker run -d \
  --pull=never \
  --name crm-hedge-shadow-bootstrap \
  -e "PROXY=${PROXY}" \
  -e "POLL_SECONDS=${POLL_SECONDS}" \
  -v "${APP_DIR}/data:/app/data" \
  -v "${APP_DIR}/reports:/app/reports" \
  "${IMAGE}" \
  "${shadow_args[@]}"

echo "部署目录：${APP_DIR}"
echo "报告服务：http://0.0.0.0:${REPORT_PORT}/fixed_version_shadow/"
echo "查看影子盘日志：docker logs -f crm-hedge-shadow-bootstrap"
echo "手动重跑影子盘：${APP_DIR}/bin/run-shadow.sh"
REMOTE

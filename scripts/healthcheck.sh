#!/bin/bash
# =============================================================================
# HashMind Production Self-Audit & Health Check
# =============================================================================
# Usage:
#   Local:  ssh root@<SERVER_IP> 'bash -s' < scripts/healthcheck.sh
#   Server: bash scripts/healthcheck.sh
#
# Environment variables (all optional, with defaults):
#   HASHMIND_DIR    — Project root (default: /opt/hashmind)
#   HASHMIND_DOMAIN — Domain name  (default: hashmind.space)
#
# Exit codes: 0 = all pass, 1 = has warnings, 2 = has failures
#
# Extending: Add new check functions following the pattern:
#   check_xxx() { ... pass/warn/fail "message"; }
#   Then add check_xxx to the CHECKS array at the bottom.
# =============================================================================

set -uo pipefail

# --- Config (overridable via env) --------------------------------------------
HASHMIND_DIR="${HASHMIND_DIR:-/opt/hashmind}"
HASHMIND_DOMAIN="${HASHMIND_DOMAIN:-hashmind.space}"

# --- Colors & Counters -------------------------------------------------------
RED='\033[0;31m'; YEL='\033[0;33m'; GRN='\033[0;32m'; NC='\033[0m'
PASS_COUNT=0; WARN_COUNT=0; FAIL_COUNT=0

pass() { ((PASS_COUNT++)); echo -e "  ${GRN}[PASS]${NC} $1"; }
warn() { ((WARN_COUNT++)); echo -e "  ${YEL}[WARN]${NC} $1"; }
fail() { ((FAIL_COUNT++)); echo -e "  ${RED}[FAIL]${NC} $1"; }

section() { echo -e "\n${NC}=== $1 ==="; }

# --- Derived Config ----------------------------------------------------------
DC="docker compose -f ${HASHMIND_DIR}/docker-compose.prod.yml"
API_URL="http://127.0.0.1:8000/api/v1"
EXPECTED_CONTAINERS=("hashmind-api" "hashmind-postgres" "hashmind-redis" "hashmind-elasticsearch")

# =============================================================================
# CHECK FUNCTIONS — Each is independent and self-contained
# =============================================================================

check_ssh_security() {
    section "SSH Security"

    local root_login
    root_login=$(grep -E '^PermitRootLogin' /etc/ssh/sshd_config 2>/dev/null | tail -1 | awk '{print $2}')
    if [[ "$root_login" == "prohibit-password" || "$root_login" == "no" ]]; then
        pass "PermitRootLogin = $root_login"
    else
        fail "PermitRootLogin = ${root_login:-not set} (should be prohibit-password)"
    fi

    local pw_auth
    pw_auth=$(grep -rh '^PasswordAuthentication' /etc/ssh/sshd_config /etc/ssh/sshd_config.d/ 2>/dev/null | tail -1 | awk '{print $2}')
    if [[ "$pw_auth" == "no" ]]; then
        pass "PasswordAuthentication = no"
    else
        fail "PasswordAuthentication = ${pw_auth:-not set} (should be no)"
    fi
}

check_firewall() {
    section "Firewall"

    if ufw status 2>/dev/null | grep -q "Status: active"; then
        pass "UFW is active"
        local open_ports
        open_ports=$(ufw status | grep ALLOW | awk '{print $1}' | sort -u | tr '\n' ' ')
        # Check only expected ports are open
        if echo "$open_ports" | grep -qvE '^(22|80|443|22/tcp|80/tcp|443/tcp)'; then
            warn "Open ports: $open_ports (expected only 22/80/443)"
        else
            pass "Only ports 22/80/443 open"
        fi
    else
        fail "UFW is not active"
    fi
}

check_env_permissions() {
    section "Environment File Security"

    local env_file="${HASHMIND_DIR}/.env"
    if [[ -f "$env_file" ]]; then
        local perms owner
        perms=$(stat -c '%a' "$env_file" 2>/dev/null || stat -f '%Lp' "$env_file" 2>/dev/null)
        owner=$(stat -c '%U:%G' "$env_file" 2>/dev/null || stat -f '%Su:%Sg' "$env_file" 2>/dev/null)
        if [[ "$perms" == "600" ]]; then
            pass ".env permissions = 600"
        else
            fail ".env permissions = $perms (should be 600)"
        fi
        if [[ "$owner" == "root:root" ]]; then
            pass ".env owner = root:root"
        else
            warn ".env owner = $owner (should be root:root)"
        fi
        # Check DEBUG is off
        if grep -q 'DEBUG=false' "$env_file"; then
            pass "DEBUG=false in production .env"
        else
            fail "DEBUG is not set to false in .env"
        fi
    else
        fail ".env file not found at $env_file"
    fi
}

check_docker_containers() {
    section "Docker Containers"

    for name in "${EXPECTED_CONTAINERS[@]}"; do
        local status
        status=$(docker inspect --format='{{.State.Status}}' "$name" 2>/dev/null)
        if [[ "$status" == "running" ]]; then
            pass "$name is running"
        else
            fail "$name status: ${status:-not found}"
        fi
    done

    # Check API runs as non-root
    local api_user
    api_user=$(docker exec hashmind-api whoami 2>/dev/null)
    if [[ "$api_user" != "root" ]]; then
        pass "API container runs as: $api_user (non-root)"
    else
        fail "API container runs as root"
    fi

    # Check no DB ports exposed to host
    local exposed
    exposed=$(docker port hashmind-postgres 2>/dev/null)
    if [[ -z "$exposed" ]]; then
        pass "PostgreSQL port not exposed to host"
    else
        fail "PostgreSQL port exposed: $exposed"
    fi
    exposed=$(docker port hashmind-redis 2>/dev/null)
    if [[ -z "$exposed" ]]; then
        pass "Redis port not exposed to host"
    else
        fail "Redis port exposed: $exposed"
    fi
}

check_api_health() {
    section "API Health"

    local response
    response=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "$API_URL/health" 2>/dev/null)
    if [[ "$response" == "200" ]]; then
        pass "GET /health returns 200"
    else
        fail "GET /health returns $response"
    fi

    response=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "$API_URL/public/stats" 2>/dev/null)
    if [[ "$response" == "200" ]]; then
        pass "GET /public/stats returns 200"
    else
        fail "GET /public/stats returns $response"
    fi
}

check_nginx() {
    section "Nginx"

    if systemctl is-active --quiet nginx; then
        pass "Nginx is running"
    else
        fail "Nginx is not running"
    fi

    # Test config validity (capture first to avoid pipefail + SIGPIPE)
    local nginx_test
    nginx_test=$(nginx -t 2>&1) || true
    if echo "$nginx_test" | grep -q "syntax is ok"; then
        pass "Nginx config syntax OK"
    else
        fail "Nginx config has errors"
    fi

    # Check security headers via localhost
    local headers
    headers=$(curl -sI --max-time 5 https://localhost/ -k 2>/dev/null)

    for h in "X-Frame-Options" "X-Content-Type-Options" "Strict-Transport-Security" "Content-Security-Policy" "Referrer-Policy" "Permissions-Policy"; do
        if echo "$headers" | grep -qi "$h"; then
            pass "Header: $h present"
        else
            fail "Header: $h missing"
        fi
    done

    # Check server version hidden
    if echo "$headers" | grep -q "Server: nginx/"; then
        fail "Nginx version exposed in Server header"
    else
        pass "Nginx version hidden"
    fi

    # Check rate limiting configured
    local nginx_full
    nginx_full=$(nginx -T 2>/dev/null) || true
    if echo "$nginx_full" | grep -q "limit_req_zone"; then
        pass "Nginx rate limiting configured"
    else
        warn "Nginx rate limiting not configured"
    fi
}

check_ssl() {
    section "SSL Certificate"

    local expiry
    expiry=$(echo | openssl s_client -servername "${HASHMIND_DOMAIN}" -connect localhost:443 2>/dev/null | openssl x509 -noout -enddate 2>/dev/null | cut -d= -f2)
    if [[ -n "$expiry" ]]; then
        local expiry_epoch now_epoch days_left
        expiry_epoch=$(date -d "$expiry" +%s 2>/dev/null || date -jf "%b %d %T %Y %Z" "$expiry" +%s 2>/dev/null)
        now_epoch=$(date +%s)
        days_left=$(( (expiry_epoch - now_epoch) / 86400 ))
        if (( days_left > 30 )); then
            pass "SSL cert expires in ${days_left} days ($expiry)"
        elif (( days_left > 7 )); then
            warn "SSL cert expires in ${days_left} days — renew soon"
        else
            fail "SSL cert expires in ${days_left} days — URGENT"
        fi
    else
        fail "Could not check SSL certificate"
    fi

    # Check certbot timer
    if systemctl is-active --quiet certbot.timer 2>/dev/null; then
        pass "Certbot auto-renewal timer active"
    else
        warn "Certbot timer not active"
    fi
}

check_fail2ban() {
    section "Fail2ban"

    if systemctl is-active --quiet fail2ban; then
        pass "fail2ban is running"
        local jails
        jails=$(fail2ban-client status 2>/dev/null | grep "Jail list" | sed 's/.*://;s/,/ /g' | xargs)
        if [[ -n "$jails" ]]; then
            pass "Active jails: $jails"
        else
            warn "No jails configured"
        fi
    else
        fail "fail2ban is not running"
    fi
}

check_backups() {
    section "Backups"

    local backup_dir="${HASHMIND_DIR}/backups"
    if [[ -d "$backup_dir" ]]; then
        local latest count
        count=$(find "$backup_dir" -name "*.sql.gz" 2>/dev/null | wc -l)
        latest=$(find "$backup_dir" -name "*.sql.gz" -printf '%T@ %p\n' 2>/dev/null | sort -rn | head -1 | awk '{print $2}')
        if [[ -n "$latest" ]]; then
            local age_hours
            age_hours=$(( ($(date +%s) - $(stat -c %Y "$latest" 2>/dev/null || echo 0)) / 3600 ))
            if (( age_hours < 48 )); then
                pass "Latest backup: $(basename "$latest") (${age_hours}h ago, $count total)"
            else
                warn "Latest backup is ${age_hours}h old (>48h): $(basename "$latest")"
            fi
        else
            warn "No backups found in $backup_dir"
        fi
    else
        fail "Backup directory not found"
    fi

    # Check cron
    if crontab -l 2>/dev/null | grep -q "backup_db.sh"; then
        pass "Backup cron job configured"
    else
        warn "No backup cron job found"
    fi
}

check_disk_memory() {
    section "Resources"

    local disk_pct
    disk_pct=$(df / | tail -1 | awk '{print $5}' | tr -d '%')
    if (( disk_pct < 80 )); then
        pass "Disk usage: ${disk_pct}%"
    elif (( disk_pct < 90 )); then
        warn "Disk usage: ${disk_pct}% (>80%)"
    else
        fail "Disk usage: ${disk_pct}% (>90%)"
    fi

    local mem_pct
    mem_pct=$(free | awk '/Mem:/ {printf("%.0f", $3/$2 * 100)}')
    if (( mem_pct < 85 )); then
        pass "Memory usage: ${mem_pct}%"
    elif (( mem_pct < 95 )); then
        warn "Memory usage: ${mem_pct}% (>85%)"
    else
        fail "Memory usage: ${mem_pct}% (>95%)"
    fi
}

# =============================================================================
# MAIN — Run all checks and print summary
# =============================================================================

echo "============================================"
echo "  HashMind Production Health Check"
echo "  $(date '+%Y-%m-%d %H:%M:%S %Z')"
echo "============================================"

# Add new checks here — order doesn't matter
CHECKS=(
    check_ssh_security
    check_firewall
    check_env_permissions
    check_docker_containers
    check_api_health
    check_nginx
    check_ssl
    check_fail2ban
    check_backups
    check_disk_memory
)

for check in "${CHECKS[@]}"; do
    $check
done

# --- Summary ------------------------------------------------------------------
echo ""
echo "============================================"
echo -e "  PASS: ${GRN}${PASS_COUNT}${NC}  WARN: ${YEL}${WARN_COUNT}${NC}  FAIL: ${RED}${FAIL_COUNT}${NC}"
echo "============================================"

if (( FAIL_COUNT > 0 )); then
    exit 2
elif (( WARN_COUNT > 0 )); then
    exit 1
else
    exit 0
fi

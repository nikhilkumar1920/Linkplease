from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.api.deps import get_db
from app.models.dm_job import DmJob
from app.models.rule import Rule

router = APIRouter(tags=["dashboard"])


@router.get("/", response_class=HTMLResponse)
async def get_dashboard():
    html_content = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>LinkPlease — DM Automation Control Center</title>
    <link href="https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;500;600;700;800&family=Plus+Jakarta+Sans:wght@300;400;500;600;700&display=swap" rel="stylesheet">
    <style>
        :root {
            --bg-dark: #090a0f;
            --panel-bg: rgba(17, 19, 32, 0.65);
            --panel-border: rgba(255, 255, 255, 0.08);
            --accent-primary: #ff3b30;
            --accent-gradient: linear-gradient(135deg, #ff3083 0%, #ff5e3a 100%);
            --text-main: #f3f4f6;
            --text-muted: #9ca3af;
            --neon-green: #10b981;
            --neon-red: #ef4444;
            --neon-amber: #f59e0b;
            --neon-purple: #8b5cf6;
            --font-display: 'Outfit', sans-serif;
            --font-sans: 'Plus Jakarta Sans', sans-serif;
        }

        * {
            box-sizing: border-box;
            margin: 0;
            padding: 0;
        }

        body {
            background-color: var(--bg-dark);
            background-image: 
                radial-gradient(at 0% 0%, rgba(255, 48, 131, 0.08) 0px, transparent 50%),
                radial-gradient(at 100% 100%, rgba(139, 92, 246, 0.08) 0px, transparent 50%);
            background-attachment: fixed;
            color: var(--text-main);
            font-family: var(--font-sans);
            min-height: 100vh;
            overflow-x: hidden;
            padding: 2rem 1.5rem;
        }

        .container {
            max-width: 1500px;
            margin: 0 auto;
        }

        .glass-panel {
            background: var(--panel-bg);
            backdrop-filter: blur(16px);
            -webkit-backdrop-filter: blur(16px);
            border: 1px solid var(--panel-border);
            border-radius: 20px;
            box-shadow: 0 8px 32px 0 rgba(0, 0, 0, 0.37);
        }

        header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 2.5rem;
            padding: 1.5rem 2rem;
        }

        .logo-section h1 {
            font-family: var(--font-display);
            font-weight: 800;
            font-size: 2.2rem;
            background: var(--accent-gradient);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            letter-spacing: -0.5px;
            display: flex;
            align-items: center;
            gap: 0.5rem;
        }

        .logo-section p {
            color: var(--text-muted);
            font-size: 0.9rem;
            margin-top: 0.25rem;
        }

        .system-status {
            display: flex;
            align-items: center;
            gap: 0.75rem;
            font-size: 0.85rem;
            padding: 0.5rem 1rem;
            background: rgba(255, 255, 255, 0.04);
            border-radius: 100px;
            border: 1px solid var(--panel-border);
        }

        .status-dot {
            width: 8px;
            height: 8px;
            background-color: var(--neon-green);
            border-radius: 50%;
            box-shadow: 0 0 10px var(--neon-green);
            animation: pulse 2s infinite;
        }

        @keyframes pulse {
            0% { transform: scale(0.9); opacity: 0.6; }
            50% { transform: scale(1.1); opacity: 1; }
            100% { transform: scale(0.9); opacity: 0.6; }
        }

        .metrics-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
            gap: 1.5rem;
            margin-bottom: 2.5rem;
        }

        .metric-card {
            padding: 2rem 1.5rem;
            position: relative;
            overflow: hidden;
            display: flex;
            flex-direction: column;
            gap: 0.5rem;
        }

        .metric-card::before {
            content: '';
            position: absolute;
            top: 0;
            left: 0;
            width: 4px;
            height: 100%;
        }

        .metric-card.sent::before { background: var(--neon-green); }
        .metric-card.failed::before { background: var(--neon-red); }
        .metric-card.queued::before { background: var(--neon-amber); }
        .metric-card.blocked::before { background: var(--neon-purple); }

        .metric-title {
            font-family: var(--font-display);
            font-size: 0.85rem;
            text-transform: uppercase;
            letter-spacing: 1px;
            color: var(--text-muted);
            font-weight: 600;
        }

        .metric-value {
            font-family: var(--font-display);
            font-size: 2.5rem;
            font-weight: 800;
            color: var(--text-main);
        }

        .main-layout {
            display: grid;
            grid-template-columns: 1fr 1.5fr;
            gap: 2rem;
        }

        @media (max-width: 1200px) {
            .main-layout {
                grid-template-columns: 1fr;
            }
        }

        .panel-header {
            padding: 1.5rem;
            border-bottom: 1px solid var(--panel-border);
            display: flex;
            justify-content: space-between;
            align-items: center;
        }

        .panel-header h2 {
            font-family: var(--font-display);
            font-size: 1.25rem;
            font-weight: 700;
            color: var(--text-main);
        }

        .rules-content {
            padding: 1.5rem;
            display: flex;
            flex-direction: column;
            gap: 1.5rem;
        }

        .rule-form {
            display: flex;
            flex-direction: column;
            gap: 1rem;
            padding-bottom: 1.5rem;
            border-bottom: 1px solid var(--panel-border);
        }

        .form-group {
            display: flex;
            flex-direction: column;
            gap: 0.5rem;
        }

        .form-group label {
            font-size: 0.85rem;
            font-weight: 600;
            color: var(--text-muted);
        }

        .form-control {
            background: rgba(255, 255, 255, 0.03);
            border: 1px solid var(--panel-border);
            border-radius: 8px;
            padding: 0.75rem 1rem;
            color: var(--text-main);
            font-family: var(--font-sans);
            font-size: 0.9rem;
        }

        .form-control:focus {
            outline: none;
            border-color: rgba(255, 48, 131, 0.5);
            background: rgba(255, 255, 255, 0.05);
        }

        textarea.form-control {
            resize: vertical;
            min-height: 80px;
        }

        .btn {
            background: var(--accent-gradient);
            border: none;
            border-radius: 8px;
            color: white;
            font-family: var(--font-display);
            font-weight: 600;
            font-size: 0.95rem;
            padding: 0.75rem 1.5rem;
            cursor: pointer;
            text-align: center;
            text-decoration: none;
            display: inline-block;
        }

        .btn:hover { opacity: 0.9; }

        .btn-connect {
            background: linear-gradient(135deg, #1877f2 0%, #1565c0 100%);
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 0.5rem;
        }

        .rules-list {
            display: flex;
            flex-direction: column;
            gap: 1rem;
            max-height: 450px;
            overflow-y: auto;
        }

        .rule-card {
            background: rgba(255, 255, 255, 0.02);
            border: 1px solid var(--panel-border);
            border-radius: 12px;
            padding: 1rem;
            display: flex;
            justify-content: space-between;
            align-items: flex-start;
            gap: 1rem;
        }

        .rule-info {
            display: flex;
            flex-direction: column;
            gap: 0.25rem;
        }

        .rule-meta {
            display: flex;
            gap: 0.5rem;
            align-items: center;
            margin-bottom: 0.25rem;
        }

        .rule-keyword {
            font-family: var(--font-display);
            font-weight: 700;
            background: rgba(255, 48, 131, 0.1);
            color: #ff3083;
            padding: 0.2rem 0.5rem;
            border-radius: 4px;
            font-size: 0.8rem;
        }

        .rule-account-badge {
            font-size: 0.75rem;
            color: var(--text-muted);
            background: rgba(255, 255, 255, 0.05);
            padding: 0.2rem 0.5rem;
            border-radius: 4px;
        }

        .rule-message {
            font-size: 0.85rem;
            color: var(--text-muted);
            line-height: 1.4;
        }

        .btn-delete {
            background: rgba(239, 68, 68, 0.1);
            color: var(--neon-red);
            border: 1px solid rgba(239, 68, 68, 0.2);
            border-radius: 6px;
            padding: 0.4rem 0.6rem;
            font-size: 0.8rem;
            cursor: pointer;
        }

        .btn-delete:hover {
            background: var(--neon-red);
            color: white;
        }

        .activity-content {
            padding: 1rem;
            overflow-x: auto;
        }

        table.activity-table {
            width: 100%;
            border-collapse: collapse;
            font-size: 0.85rem;
        }

        table.activity-table th {
            text-align: left;
            padding: 0.75rem 1rem;
            color: var(--text-muted);
            font-weight: 600;
            border-bottom: 1px solid var(--panel-border);
        }

        table.activity-table td {
            padding: 0.9rem 1rem;
            border-bottom: 1px solid rgba(255, 255, 255, 0.03);
            color: var(--text-main);
        }

        .status-badge {
            display: inline-block;
            padding: 0.25rem 0.5rem;
            border-radius: 4px;
            font-size: 0.75rem;
            font-weight: 600;
            text-transform: uppercase;
        }

        .status-badge.queued { background: rgba(245, 158, 11, 0.1); color: var(--neon-amber); }
        .status-badge.sending { background: rgba(59, 130, 246, 0.1); color: #3b82f6; }
        .status-badge.delivered { background: rgba(16, 185, 129, 0.1); color: var(--neon-green); }
        .status-badge.failed { background: rgba(239, 68, 68, 0.1); color: var(--neon-red); }

        .time-cell {
            color: var(--text-muted);
            white-space: nowrap;
        }
    </style>
</head>
<body>
    <div class="container">
        <!-- Header -->
        <header class="glass-panel">
            <div class="logo-section">
                <h1>LinkPlease</h1>
                <p>Instagram DM Automation Control Center</p>
            </div>
            <div class="system-status">
                <div class="status-dot"></div>
                <span>Assignment Simulator Live</span>
            </div>
        </header>

        <!-- Metrics Grid -->
        <section class="metrics-grid">
            <div class="glass-panel metric-card sent">
                <span class="metric-title">DMs Sent (Delivered)</span>
                <span class="metric-value" id="stats-sent">0</span>
            </div>
            <div class="glass-panel metric-card failed">
                <span class="metric-title">DMs Failed</span>
                <span class="metric-value" id="stats-failed">0</span>
            </div>
            <div class="glass-panel metric-card queued">
                <span class="metric-title">DMs Queued / Sending</span>
                <span class="metric-value" id="stats-queued">0</span>
            </div>
            <div class="glass-panel metric-card blocked">
                <span class="metric-title">Duplicates Blocked</span>
                <span class="metric-value" id="stats-blocked">0</span>
            </div>
        </section>

        <!-- Main Content Layout -->
        <div class="main-layout">
            <!-- Left Column: Rules Manager -->
            <section class="glass-panel">
                <div class="panel-header">
                    <h2>Rules Configuration</h2>
                </div>
                <div class="rules-content">
                    <form class="rule-form" id="create-rule-form">
                        <div class="form-group" style="display: none;">
                            <label for="rule-account">Linked Instagram Account</label>
                            <select id="rule-account" class="form-control">
                                <option value="" selected>Global / Assignment Simulator</option>
                            </select>
                        </div>
                        <div class="form-group">
                            <label for="keyword">Trigger Keyword</label>
                            <input type="text" id="keyword" class="form-control" placeholder="e.g. PRICE" required>
                        </div>
                        <div class="form-group">
                            <label for="dm_message">DM Response Message</label>
                            <textarea id="dm_message" class="form-control" placeholder="Here's the price list!" required></textarea>
                        </div>
                        <button type="submit" class="btn">Create Rule</button>
                    </form>

                    <div class="rules-list" id="rules-list-container">
                        <!-- Rules populated dynamically -->
                    </div>
                </div>
            </section>

            <!-- Right Column: Recent Activity -->
            <section class="glass-panel">
                <div class="panel-header">
                    <h2>Live Activity Log</h2>
                </div>
                <div class="activity-content">
                    <table class="activity-table">
                        <thead>
                            <tr>
                                <th>User ID</th>
                                <th>Status</th>
                                <th>Attempts</th>
                                <th>Updated At</th>
                                <th>Details</th>
                            </tr>
                        </thead>
                        <tbody id="activity-table-body">
                            <tr>
                                <td colspan="5" style="text-align: center; color: var(--text-muted); padding: 2rem;">
                                    Loading activity log...
                                </td>
                            </tr>
                        </tbody>
                    </table>
                </div>
            </section>
        </div>
    </div>

    <script>
        let connectedAccounts = [];

        async function fetchStats() {
            try {
                const response = await fetch('/stats');
                const data = await response.json();
                document.getElementById('stats-sent').innerText = data.sent;
                document.getElementById('stats-failed').innerText = data.failed;
                document.getElementById('stats-queued').innerText = data.queued;
                document.getElementById('stats-blocked').innerText = data.duplicates_blocked;
            } catch (e) {
                console.error("Error fetching stats:", e);
            }
        }

        async function fetchAccounts() {
            try {
                const response = await fetch('/auth/accounts');
                connectedAccounts = await response.json();
                
                const container = document.getElementById('accounts-list-container');
                const selectElement = document.getElementById('rule-account');
                
                // Keep selected value
                const selectedVal = selectElement.value;
                
                // Populate Select Dropdown
                selectElement.innerHTML = '<option value="">Global / Assignment Simulator</option>' + 
                    connectedAccounts.map(acc => `<option value="${acc.id}">@${escapeHtml(acc.username)}</option>`).join('');
                
                if (selectedVal && connectedAccounts.some(acc => acc.id === selectedVal)) {
                    selectElement.value = selectedVal;
                }

                // Populate Connections Panel
                if (connectedAccounts.length === 0) {
                    container.innerHTML = `<div style="text-align: center; color: var(--text-muted); font-size: 0.85rem; padding: 1rem;">No Instagram accounts connected. Click above to connect!</div>`;
                    return;
                }

                container.innerHTML = connectedAccounts.map(acc => `
                    <div class="account-card">
                        <div class="account-info">
                            <span class="account-username">@${escapeHtml(acc.username)}</span>
                            <span class="account-id">ID: ${escapeHtml(acc.instagram_business_id)}</span>
                        </div>
                        <button class="btn-delete" onclick="disconnectAccount('${acc.id}')">Disconnect</button>
                    </div>
                `).join('');
            } catch (e) {
                console.error("Error fetching accounts:", e);
            }
        }

        async function fetchRules() {
            try {
                const response = await fetch('/rules');
                const rules = await response.json();
                const container = document.getElementById('rules-list-container');
                
                if (rules.length === 0) {
                    container.innerHTML = `<div style="text-align: center; color: var(--text-muted); font-size: 0.9rem; padding: 1rem;">No rules configured. Create one above!</div>`;
                    return;
                }

                container.innerHTML = rules.map(rule => {
                    const matchedAccount = connectedAccounts.find(acc => acc.id === rule.instagram_account_id);
                    const accountName = matchedAccount ? `@${matchedAccount.username}` : 'Global/Simulator';
                    
                    return `
                        <div class="rule-card">
                            <div class="rule-info">
                                <div class="rule-meta">
                                    <span class="rule-keyword">${escapeHtml(rule.keyword)}</span>
                                    <span class="rule-account-badge">${escapeHtml(accountName)}</span>
                                </div>
                                <span class="rule-message">${escapeHtml(rule.dm_message)}</span>
                            </div>
                            <button class="btn-delete" onclick="deleteRule('${rule.rule_id}')">Deactivate</button>
                        </div>
                    `;
                }).join('');
            } catch (e) {
                console.error("Error fetching rules:", e);
            }
        }

        async function fetchActivity() {
            try {
                const response = await fetch('/stats/jobs');
                const jobs = await response.json();
                const tbody = document.getElementById('activity-table-body');
                
                if (jobs.length === 0) {
                    tbody.innerHTML = `<tr><td colspan="5" style="text-align: center; color: var(--text-muted); padding: 2rem;">No recent activities found.</td></tr>`;
                    return;
                }

                tbody.innerHTML = jobs.map(job => {
                    const formattedTime = new Date(job.updated_at).toLocaleTimeString();
                    const errorMsg = job.error_message ? `<span style="color: var(--neon-red);" title="${escapeHtml(job.error_message)}">⚠ Error</span>` : '—';
                    return `
                        <tr>
                            <td><code>${escapeHtml(job.user_id)}</code></td>
                            <td><span class="status-badge ${job.status}">${job.status}</span></td>
                            <td>${job.attempt_count}</td>
                            <td class="time-cell">${formattedTime}</td>
                            <td>${errorMsg}</td>
                        </tr>
                    `;
                }).join('');
            } catch (e) {
                console.error("Error fetching activity:", e);
            }
        }

        async function deleteRule(ruleId) {
            if (confirm("Are you sure you want to deactivate this rule?")) {
                try {
                    await fetch(`/rules/${ruleId}`, { method: 'DELETE' });
                    fetchRules();
                } catch (e) {
                    console.error("Error deleting rule:", e);
                }
            }
        }

        async function disconnectAccount(accId) {
            if (confirm("Are you sure you want to disconnect this Instagram Account? All associated rules will be deleted.")) {
                try {
                    await fetch(`/auth/accounts/${accId}`, { method: 'DELETE' });
                    await fetchAccounts();
                    fetchRules();
                } catch (e) {
                    console.error("Error disconnecting account:", e);
                }
            }
        }

        document.getElementById('create-rule-form').addEventListener('submit', async (e) => {
            e.preventDefault();
            const keyword = document.getElementById('keyword').value;
            const dm_message = document.getElementById('dm_message').value;
            const selectValue = document.getElementById('rule-account').value;
            const instagram_account_id = selectValue ? selectValue : null;

            try {
                const response = await fetch('/rules', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ keyword, dm_message, instagram_account_id })
                });

                if (response.ok) {
                    document.getElementById('keyword').value = '';
                    document.getElementById('dm_message').value = '';
                    fetchRules();
                } else {
                    alert("Failed to create rule");
                }
            } catch (e) {
                console.error("Error creating rule:", e);
            }
        });

        function escapeHtml(unsafe) {
            if (!unsafe) return '';
            return unsafe
                 .replace(/&/g, "&amp;")
                 .replace(/</g, "&lt;")
                 .replace(/>/g, "&gt;")
                 .replace(/"/g, "&quot;")
                 .replace(/'/g, "&#039;");
        }

        async function startPolling() {
            await fetchStats();
            await fetchAccounts();
            await fetchRules();
            await fetchActivity();
            
            setInterval(async () => {
                await fetchStats();
                await fetchActivity();
            }, 3000);
        }

        window.onload = startPolling;
    </script>
</body>
</html>
"""
    return html_content


@router.get("/stats/jobs", response_model=list[dict])
async def get_recent_jobs(db: AsyncSession = Depends(get_db)):
    """Fetch the 20 most recently processed DM jobs."""
    result = await db.execute(
        select(DmJob).order_by(DmJob.updated_at.desc()).limit(20)
    )
    jobs = result.scalars().all()
    return [
        {
            "id": str(job.id),
            "rule_id": str(job.rule_id),
            "user_id": job.user_id,
            "comment_id": job.comment_id,
            "status": job.status,
            "attempt_count": job.attempt_count,
            "error_message": job.error_message,
            "updated_at": job.updated_at.isoformat() if job.updated_at else None,
        }
        for job in jobs
    ]

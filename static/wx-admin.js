const wxEl = id => document.getElementById("wx" + id);
const wxMoney = value => "¥" + Number(value || 0).toFixed(6);
function wxRender({users, prices, enrolling}) {
    wxEl("Summary").textContent = users.length + " 个账号 · " +
        users.filter(u => u.running).length + " 个进程运行中" + (enrolling ? " · 正在扫码" : "");
    wxEl("Rates").textContent = prices ?
        "估算单价 · 输入 ¥" + prices.incoming + " / 输出 ¥" + prices.outgoing + "（每百万 Token）" :
        "尚未设置单价，点击配置估费";
    if (prices) for (const [key,value] of Object.entries(prices))
        wxEl("Prices").elements[key].value = value;
    const rows = wxEl("Rows");
    rows.replaceChildren();
    for (const u of users) {
        const row = rows.insertRow();
        const owner = u.account === "@owner";
        const name = owner ? "本人" : u.account;
        function cell(text, note) {
            const td = row.insertCell();
            td.textContent = text;
            if (note) td.appendChild(document.createElement("small")).textContent = note;
            return td;
        }
        cell(name, u.last?.replace("T"," ") || "暂无请求");
        cell(u.running ? "运行中" : "未运行", u.enabled ? "已启用" : "已停用");
        cell((u.today || 0) + " / " + u.total);
        cell((u.tokens || 0).toLocaleString(), u.incomplete ? u.incomplete + " 次上报不完整或处理中" : "");
        cell(prices ? wxMoney(u.daily) + " / " + wxMoney(u.cost) : "未配置",
             u.unpriced ? u.unpriced + " 次未定价" : "");
        cell(u.requests ? u.requests + " 次" : "次数不限", u.budget ? "¥" + u.budget : "费用不限");
        const actions = cell("");
        function button(label, fn) {
            const b = document.createElement("button");
            b.textContent = label;
            b.onclick = fn;
            actions.append(b);
        }
        button("额度", () => {
            wxEl("Title").textContent = name + " · 每日上限";
            for (const key of ["account","requests","budget"])
                wxEl("Limits").elements[key].value = u[key];
            wxEl("Dialog").showModal();
        });
        if (!owner) {
            if (u.enabled) button("停用", () => {
                if (confirm("停用 " + name + "？已发出的请求仍可能计费。"))
                    wxRefresh("stop", {account:name});
            });
            if (!u.enabled || !u.running) button("启用并启动", () => wxRefresh("start", {account:name}));
        }
    }
}
async function wxRefresh(action="list", data={}) {
    const notice = wxEl("Notice");
    notice.textContent = "正在处理…";
    try {
        const res = await fetch("/api/admin/weixin", {
            method:"POST", headers:{"Content-Type":"application/json","X-WX-Admin":"1"},
            body:JSON.stringify({action,...data})
        });
        const body = await res.json();
        if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "请检查代号与数值范围");
        wxRender(body);
        if (action === "limits") wxEl("Dialog").close();
        notice.textContent = action === "invite" ? "已请求扫码，请在本机完成两次扫码后刷新。未弹窗请查看 data/weixin/enroll.log。" :
            action === "list" ? "" : "已提交，进程状态可稍后刷新确认。";
    } catch (e) {
        if (wxEl("Dialog").open) alert(e.message);
        notice.textContent = e.message;
    }
}
for (const id of ["Invite","Prices","Limits"]) {
    wxEl(id).onsubmit = event => {
        event.preventDefault();
        wxRefresh(id.toLowerCase(), Object.fromEntries(new FormData(event.target)));
    };
}

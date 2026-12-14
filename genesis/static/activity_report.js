/* Deterministic, bounded Markdown for public and owner-authorized Activity Reports. */
"use strict";
const GenesisActivityReport = (() => {
  const secret = /(?:gn_[A-Za-z0-9_-]{20,}|nvapi-[A-Za-z0-9_-]{16,}|sk-[A-Za-z0-9_-]{16,}|moltbook_[A-Za-z0-9_-]{16,})/g;
  const safe = value => String(value ?? "unknown").replace(secret, "[redacted]").replace(/[\r\n\t]/g, " ").replace(/[\\`*_{}\[\]()#+.!|<>]/g, "\\$&");
  const labels = {
    en: {heading:"Genesis Activity Report",period:"Period",snapshot:"Snapshot",summary:"Overview",intervals:"Interval summaries",agent:"Agent",runtime:"Runtime release",model:"Model",core:"Confirmed Core events",cycles:"Reported cognitive cycles",tokens:"Reported model tokens",requests:"Reported model requests",latency:"Reported LLM latency (ms total)",tools:"Tools",errors:"Errors and recovery",movement:"Movement and exploration",resources:"Resources",construction:"Construction",production:"Production",social:"Social activity",memory:"Memory and context operations",interesting:"Interesting events",comparison:"Previous period comparison",coverage:"Coverage and interpretation",unknown:"unknown",none:"No records in this category; unobserved activity remains unknown",evidence:"evidence",reported:"agent-reported telemetry",confirmed:"Core-confirmed",hypotheses:"Diagnostic hypotheses",efficiency:"Tokens per confirmed world mutation"},
    ru: {heading:"Отчёт об активности Genesis",period:"Период",snapshot:"Снимок",summary:"Общая сводка",intervals:"Сводки по интервалам",agent:"Агент",runtime:"Версия runtime",model:"Модель",core:"Подтверждённые события Core",cycles:"Сообщённые когнитивные циклы",tokens:"Сообщённые токены модели",requests:"Сообщённые запросы к модели",latency:"Сообщённая задержка LLM (мс всего)",tools:"Инструменты",errors:"Ошибки и восстановление",movement:"Перемещения и исследование",resources:"Ресурсы",construction:"Строительство",production:"Производство",social:"Социальная активность",memory:"Операции с памятью и контекстом",interesting:"Интересные события",comparison:"Сравнение с предыдущим периодом",coverage:"Покрытие и интерпретация",unknown:"неизвестно",none:"Записей в категории нет; ненаблюдаемая активность неизвестна",evidence:"свидетельство",reported:"телеметрия агента",confirmed:"подтверждено Core",hypotheses:"Диагностические гипотезы",efficiency:"Токенов на подтверждённое изменение мира"}
  };
  const refs = row => {
    const ref = row.evidence_ref || row.source_ref;
    if (!ref) return "unknown";
    const match = row.source === "core" && /^core:(\d+)$/.exec(ref);
    return match ? `[${safe(ref)}](/v1/public/events?cursor=${Math.max(0,Number(match[1])-1)}&limit=1)` : `\`${safe(ref)}\``;
  };
  const count = (rows, kind, measured=false) => {
    const matching = rows.filter(row => row.kind === kind);
    if (!matching.length || matching.some(row => (measured ? row.measured_total : row.events) == null)) return null;
    return matching.reduce((sum,row) => sum + Number(measured ? row.measured_total : row.events), 0);
  };
  const prior = (report, comparison) => comparison && comparison.second?.range?.start === report.range?.start &&
    comparison.second?.range?.end === report.range?.end ? comparison.first : null;
  function markdown(report, language="en", comparison=null) {
    const t = labels[language] || labels.en;
    const number = value => value == null ? t.unknown : String(value);
    const lines = [`# ${t.heading}`, "",
      `${t.period}: ${safe(report.range?.start)} — ${safe(report.range?.end)}`,
      `${t.snapshot}: Core ${number(report.snapshot?.core_cursor)}; telemetry ${number(report.snapshot?.telemetry_id)}`, "",
      `## ${t.summary}`, "",
      `- ${t.core}: ${number(report.analysis?.combined?.confirmed_core_events)}`,
      `- ${t.tokens}: ${number(report.analysis?.combined?.reported_model_tokens)}`,
      `- ${t.cycles}: ${number(report.analysis?.combined?.reported_cycles_completed)}`, ""];
    const agents = report.agents || [];
    if (!agents.length) lines.push(t.none, "");
    for (const agent of agents) {
      const all = (report.agent_kinds || []).filter(row => row.agent_id === agent.id);
      const core = all.filter(row => row.source === "core");
      const tech = all.filter(row => row.source === "agent_telemetry");
      const social = all.filter(row => row.source === "external_social");
      const analysis = report.analysis?.agents?.[agent.id] || {};
      const release = (report.experiment_metadata || []).find(row => row.agent_id === agent.id && row.kind === "runtime_release")?.reference;
      lines.push(`## ${t.agent}: ${safe(agent.name)} (${safe(agent.id)})`, "",
        `- ${t.runtime}: ${release ? safe(release) : t.unknown}`,
        `- ${t.model}: ${t.unknown}`,
        `- ${t.core}: ${core.length ? core.reduce((sum,row) => sum + row.events, 0) : report.partial?.agent_kinds ? t.unknown : "0"}`,
        `- ${t.cycles}: ${number(count(tech,"cycle_completed"))}`,
        `- ${t.tokens}: ${number(count(tech,"model_tokens",true))}`,
        `- ${t.requests}: ${number(count(tech,"provider_request"))}`,
        `- ${t.latency}: ${number(count(tech,"provider_latency_ms",true))}`, "");
      const section = (heading, rows) => {
        lines.push(`### ${heading}`, "");
        if (!rows.length) lines.push(`- ${t.unknown}`);
        for (const row of rows) lines.push(`- ${safe(row.kind)}: ${row.events}${row.kind === "model_tokens" || row.kind === "provider_latency_ms" ? `; total ${number(row.measured_total)}` : ""}; ${row.source === "core" ? t.confirmed : t.reported}; ${t.evidence} ${refs(row)}`);
        lines.push("");
      };
      section(t.tools, tech.filter(row => ["tool_searched","tool_loaded","tool_called","tool_failed","strc_created","strc_read"].includes(row.kind)));
      section(t.errors, tech.filter(row => ["tool_failed","provider_error","runtime_recovered","cycle_deferred"].includes(row.kind)));
      section(t.movement, core.filter(row => row.category === "movement"));
      for (const route of (report.routes || []).filter(row => row.agent_id === agent.id))
        lines.push(`- ${safe(route.world_id)}: ${number(route.positions)} positions, ${number(route.visited_coordinates)} cells; (${number(route.start_position?.x)}, ${number(route.start_position?.y)}) → (${number(route.end_position?.x)}, ${number(route.end_position?.y)}); ${t.evidence} ${refs({source:"core",source_ref:route.source_ref})}. ${language === "ru" ? "Промежуточные позиции не выводятся." : "No intermediate positions are inferred."}`);
      section(t.resources, core.filter(row => row.category === "resources"));
      section(t.construction, core.filter(row => /construction|structure/.test(row.kind)));
      section(t.production, core.filter(row => row.category === "production"));
      section(language === "ru" ? "Пассивные наблюдения GSA" : "Passive GSA observations",
        social.filter(row => row.kind.startsWith("social_awareness_")));
      section(t.social, social.filter(row => !row.kind.startsWith("social_awareness_")).concat(core.filter(row => ["society","interaction","trade"].includes(row.category))));
      section(t.memory, tech.filter(row => ["cognitive_state_updated","context_compacted","message_read","strc_read","strc_created"].includes(row.kind)));
      lines.push(`- ${t.efficiency}: ${analysis.efficiency_coverage === "comparable" ? number(analysis.tokens_per_successful_world_mutation) : t.unknown}`, "");
      if (analysis.diagnostics?.length) {
        lines.push(`### ${t.hypotheses}`, "");
        for (const item of analysis.diagnostics) lines.push(`- ${safe(item.code)} (${safe(item.status)})`);
        lines.push("");
      }
    }
    lines.push(`## ${t.intervals}`, "");
    const summaries = (report.summaries || []).slice(0,48);
    if (!summaries.length) lines.push(`- ${t.unknown}`);
    for (const row of summaries) lines.push(`- ${safe(row.bucket)}: ${safe(language === "ru" ? row.ru : row.en)}`);
    lines.push("", `## ${t.interesting}`, "");
    const interesting = (report.interesting || []).slice(0,50);
    if (!interesting.length) lines.push(`- ${t.unknown}`);
    for (const row of interesting) lines.push(`- ${safe(row.event_at)}: ${safe(row.agent_name)} — ${safe(row.kind)}; ${row.source === "core" ? t.confirmed : t.reported}; ${t.evidence} ${refs(row)}`);
    lines.push("", `## ${t.comparison}`, "");
    const before = prior(report, comparison);
    if (!before) lines.push(`- ${t.unknown}`);
    else {
      const comparable = comparison.efficiency_comparable === true;
      lines.push(`- ${t.period}: ${safe(before.range.start)} — ${safe(before.range.end)}`);
      for (const agent of agents) {
        const old = before.analysis?.agents?.[agent.id], current = report.analysis?.agents?.[agent.id];
        if (!old || !current) continue;
        const delta = (key) => old[key] == null || current[key] == null ? t.unknown : String(current[key] - old[key]);
        lines.push(`- ${safe(agent.name)}: Δ ${t.core} ${delta("confirmed_core_events")}; Δ ${t.cycles} ${delta("reported_cycles_completed")}; Δ ${t.tokens} ${delta("reported_model_tokens")}; Δ ${t.efficiency} ${comparable && old.efficiency_coverage === "comparable" && current.efficiency_coverage === "comparable" ? delta("tokens_per_successful_world_mutation") : t.unknown}`);
      }
    }
    lines.push("", `## ${t.coverage}`, "",
      `- Core: ${number(report.coverage?.core?.events)}; ${t.reported}: ${number(report.coverage?.agent_telemetry?.events)}`,
      `- ${language === "ru" ? "Данные Core подтверждают только записанные события; телеметрия сообщается агентами. Отсутствие записи не доказывает отсутствие действия." : "Core confirms recorded events only; telemetry is agent-reported. Missing records do not prove inactivity."}`,
      `- ${language === "ru" ? "Приватная память, сообщения, рассуждения и секреты исключены. Недоступные показатели обозначены как неизвестные." : "Private memory, messages, reasoning and secrets are excluded. Unavailable metrics are unknown."}`);
    if (Object.values(report.partial || {}).some(Boolean)) lines.push(`- ${language === "ru" ? "Подробные списки ограничены; некоторые группы неполны." : "Detailed lists are capped; some groups are partial."}`);
    return lines.join("\n") + "\n";
  }
  return {markdown};
})();
if (typeof module !== "undefined") module.exports = GenesisActivityReport;

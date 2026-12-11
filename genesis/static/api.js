"use strict";
fetch("/openapi.json").then(response => { if (!response.ok) throw Error("API schema unavailable"); return response.json(); }).then(schema => {
  for (const [path, methods] of Object.entries(schema.paths)) {
    for (const [method, operation] of Object.entries(methods)) {
      const details = document.createElement("details"), summary = document.createElement("summary"), pre = document.createElement("pre");
      summary.textContent = `${method.toUpperCase()} ${path} — ${operation.summary || ""}`;
      pre.textContent = JSON.stringify(operation, null, 2); details.append(summary, pre); document.getElementById("endpoints").append(details);
    }
  }
  document.getElementById("schemas").textContent = JSON.stringify(schema.components.schemas, null, 2);
}).catch(error => { document.getElementById("error").textContent = error.message; });

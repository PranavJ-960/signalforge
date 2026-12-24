"use strict";
(async () => {
  try {
    const response = await fetch("/openapi.json");
    if (!response.ok) throw new Error("API reference is unavailable.");
    const spec = await response.json();
    const reference = document.getElementById("api-reference");
    reference.replaceChildren();
    for (const [path, methods] of Object.entries(spec.paths)) {
      for (const [method, operation] of Object.entries(methods)) {
        const section = document.createElement("section"); section.className = "panel endpoint";
        const heading = document.createElement("h2");
        const verb = document.createElement("span"); verb.className = "verb"; verb.textContent = method.toUpperCase();
        heading.append(verb, document.createTextNode(path));
        const description = document.createElement("p");
        description.textContent = `${operation.summary || ""} · Responses: ${Object.keys(operation.responses).join(", ")}`;
        section.append(heading, description);
        if (operation.requestBody) {
          const body = document.createElement("pre");
          body.textContent = JSON.stringify(operation.requestBody.content["application/json"].schema, null, 2);
          section.append(body);
        }
        reference.append(section);
      }
    }
    const schemas = document.getElementById("api-schemas");
    for (const [name, schema] of Object.entries(spec.components?.schemas || {})) {
      const heading = document.createElement("h3"); heading.textContent = name;
      const details = document.createElement("pre"); details.textContent = JSON.stringify(schema, null, 2);
      schemas.append(heading, details);
    }
  } catch (error) { document.getElementById("api-reference").textContent = error.message; }
})();

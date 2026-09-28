// Thin wrappers over the /lyrebird routes. api.fetchApi adds ComfyUI's /api prefix.
import { api } from "../../scripts/api.js";

const JSON_HEADERS = { "Content-Type": "application/json" };

async function json(res) {
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw Object.assign(new Error(data.error || `HTTP ${res.status}`), { status: res.status });
    return data;
}

export const getSchema = () => api.fetchApi("/lyrebird/schema").then(json);
export const getPresets = () => api.fetchApi("/lyrebird/presets").then(json);

export const savePreset = (body) =>
    api.fetchApi("/lyrebird/presets", { method: "POST", headers: JSON_HEADERS, body: JSON.stringify(body) }).then(json);

export const deletePreset = (slug) =>
    api.fetchApi(`/lyrebird/presets/${encodeURIComponent(slug)}`, { method: "DELETE" }).then(json);

async function audio(res, emptyStatus) {
    if (res.status === emptyStatus) return null;
    if (!res.ok) await json(res);
    return res.arrayBuffer();
}

export const fetchInput = (nodeId) =>
    api.fetchApi(`/lyrebird/input/${encodeURIComponent(nodeId)}`).then((res) => audio(res, 404));

export const fetchPreview = (body, signal) =>
    api.fetchApi("/lyrebird/preview", { method: "POST", headers: JSON_HEADERS, body: JSON.stringify(body), signal })
        .then((res) => audio(res, 204));

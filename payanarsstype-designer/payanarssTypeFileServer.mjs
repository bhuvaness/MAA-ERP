import http from 'node:http';
import path from 'node:path';
import { mkdir, readFile, writeFile, rename } from 'node:fs/promises';

const PORT = Number(process.env.PAYANARSS_TYPES_PORT || 3001);
const DATA_DIR = path.resolve(process.cwd(), 'public', 'data');
const ROOT_FILE = 'PayanarssTypeScript.json';
const MAX_BODY_BYTES = 20 * 1024 * 1024;

const send = (res, status, payload) => {
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Access-Control-Allow-Origin': 'http://localhost:8080',
    'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
    'Access-Control-Allow-Headers': 'Content-Type',
  });
  res.end(JSON.stringify(payload));
};

const validId = (id) => typeof id === 'string' && /^[a-zA-Z0-9_-]+$/.test(id);

async function readJsonArray(filePath) {
  try {
    const raw = await readFile(filePath, 'utf8');
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) throw new Error(`Expected JSON array in ${path.basename(filePath)}`);
    return parsed;
  } catch (error) {
    if (error.code === 'ENOENT') return [];
    throw error;
  }
}

async function writeJsonAtomic(filePath, data) {
  const tempPath = `${filePath}.${process.pid}.tmp`;
  await writeFile(tempPath, JSON.stringify(data, null, 2) + '\n', 'utf8');
  await rename(tempPath, filePath);
}

async function readAllTypes() {
  const roots = await readJsonArray(path.join(DATA_DIR, ROOT_FILE));
  const all = [];
  const seenIds = new Set();
  const visitedParents = new Set();

  const addRecords = (records) => {
    for (const record of records) {
      if (!record || typeof record.Id !== 'string' || typeof record.ParentId !== 'string') {
        throw new Error('Invalid PayanarssType record: Id and ParentId are required.');
      }
      if (!seenIds.has(record.Id)) {
        seenIds.add(record.Id);
        all.push(record);
      }
    }
  };

  addRecords(roots);

  async function loadChildren(parentId) {
    if (!validId(parentId) || visitedParents.has(parentId)) return;
    visitedParents.add(parentId);
    const children = await readJsonArray(path.join(DATA_DIR, `${parentId}.json`));
    addRecords(children);
    for (const child of children) {
      if (child && child.Id !== child.ParentId && validId(child.Id)) {
        await loadChildren(child.Id);
      }
    }
  }

  for (const root of roots) {
    if (root && root.Id === root.ParentId) await loadChildren(root.Id);
  }

  return all;
}

async function saveAllTypes(types) {
  if (!Array.isArray(types)) throw new Error('Request body must contain a types array.');

  const ids = new Set();
  for (const item of types) {
    if (!item || !validId(item.Id) || !validId(item.ParentId)) {
      throw new Error('Every record must have valid Id and ParentId values (letters, numbers, _ or -).');
    }
    if (ids.has(item.Id)) throw new Error(`Duplicate Id: ${item.Id}`);
    ids.add(item.Id);
  }

  const roots = types.filter((item) => item.Id === item.ParentId);
  const grouped = new Map();
  for (const item of types) {
    if (item.Id === item.ParentId) continue;
    if (!grouped.has(item.ParentId)) grouped.set(item.ParentId, []);
    grouped.get(item.ParentId).push(item);
  }

  await mkdir(DATA_DIR, { recursive: true });
  await writeJsonAtomic(path.join(DATA_DIR, ROOT_FILE), roots);

  for (const [parentId, children] of grouped) {
    await writeJsonAtomic(path.join(DATA_DIR, `${parentId}.json`), children);
  }

  return { rootCount: roots.length, childCount: types.length - roots.length, parentFiles: grouped.size, count: types.length };
}

const server = http.createServer(async (req, res) => {
  if (req.method === 'OPTIONS') return send(res, 204, {});

  try {
    if (req.method === 'GET' && req.url === '/api/load-types') {
      await mkdir(DATA_DIR, { recursive: true });
      const types = await readAllTypes();
      return send(res, 200, { success: true, types, count: types.length });
    }

    if (req.method === 'POST' && req.url === '/api/save-types') {
      let body = '';
      for await (const chunk of req) {
        body += chunk;
        if (Buffer.byteLength(body) > MAX_BODY_BYTES) {
          return send(res, 413, { success: false, error: 'Request is too large.' });
        }
      }
      const parsed = JSON.parse(body || '{}');
      const result = await saveAllTypes(parsed.types);
      return send(res, 200, { success: true, ...result });
    }

    return send(res, 404, { success: false, error: 'Not found' });
  } catch (error) {
    console.error('[PayanarssType file server]', error);
    return send(res, 500, { success: false, error: error.message || 'Server error' });
  }
});

server.listen(PORT, () => {
  console.log(`PayanarssType file server running at http://localhost:${PORT}`);
  console.log(`JSON files directory: ${DATA_DIR}`);
});

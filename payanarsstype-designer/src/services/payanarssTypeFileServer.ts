
import http, { IncomingMessage, ServerResponse } from "node:http";
import path from "node:path";
import {
    mkdir,
    readFile,
    writeFile,
    rename
} from "node:fs/promises";

const PORT = 3001;

const DATA_DIR = path.resolve(
    process.cwd(),
    "public",
    "data"
);

const ROOT_FILE = "PayanarssTypeScript.json";

const ALLOWED_ORIGIN = "http://localhost:8080";

interface PayanarssType {
    Id: string;
    ParentId: string;
    Name: string;
    PayanarssTypeId: string;
    Attributes: unknown[];
    Description: string | null;
    [key: string]: unknown;
}

function sendResponse(
    res: ServerResponse,
    status: number,
    data: unknown
) {
    res.writeHead(status, {
        "Content-Type": "application/json",
        "Access-Control-Allow-Origin": ALLOWED_ORIGIN,
        "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type"
    });

    res.end(JSON.stringify(data));
}

function isValidId(id: unknown): id is string {
    return (
        typeof id === "string" &&
        /^[a-zA-Z0-9_-]+$/.test(id)
    );
}

async function readJsonArray(
    filePath: string
): Promise<PayanarssType[]> {
    try {
        const content = await readFile(filePath, "utf8");
        const records = JSON.parse(content);

        if (!Array.isArray(records)) {
            throw new Error(
                `Invalid JSON array: ${path.basename(filePath)}`
            );
        }

        return records;

    } catch (error) {
        if (
            error instanceof Error &&
            "code" in error &&
            error.code === "ENOENT"
        ) {
            return [];
        }

        throw error;
    }
}

async function writeJsonAtomic(
    filePath: string,
    records: PayanarssType[]
): Promise<void> {
    const tempPath = `${filePath}.${process.pid}.tmp`;

    await writeFile(
        tempPath,
        JSON.stringify(records, null, 2),
        "utf8"
    );

    await rename(tempPath, filePath);
}

// SAVE
async function saveTypes(
    types: PayanarssType[]
) {
    if (!Array.isArray(types)) {
        throw new Error("Invalid types array.");
    }

    const ids = new Set<string>();

    for (const item of types) {
        if (
            !item ||
            !isValidId(item.Id) ||
            !isValidId(item.ParentId)
        ) {
            throw new Error("Invalid Id or ParentId.");
        }

        if (ids.has(item.Id)) {
            throw new Error(`Duplicate Id: ${item.Id}`);
        }

        ids.add(item.Id);
    }

    const rootTypes = types.filter(
        item => item.Id === item.ParentId
    );

    const childrenByParent = new Map<
        string,
        PayanarssType[]
    >();

    for (const item of types) {
        if (item.Id === item.ParentId) continue;

        const children =
            childrenByParent.get(item.ParentId) ?? [];

        children.push(item);

        childrenByParent.set(item.ParentId, children);
    }

    await mkdir(DATA_DIR, { recursive: true });

    // Save root-level records
    await writeJsonAtomic(
        path.join(DATA_DIR, ROOT_FILE),
        rootTypes
    );

    // Save children in their parent's file
    for (const [parentId, children] of childrenByParent) {
        await writeJsonAtomic(
            path.join(DATA_DIR, `${parentId}.json`),
            children
        );
    }

    return {
        rootCount: rootTypes.length,
        childCount: types.length - rootTypes.length,
        parentFiles: childrenByParent.size,
        totalCount: types.length
    };
}

// RECURSIVE LOAD
async function loadAllTypes(): Promise<PayanarssType[]> {
    const rootTypes = await readJsonArray(
        path.join(DATA_DIR, ROOT_FILE)
    );

    const allTypes: PayanarssType[] = [];
    const loadedIds = new Set<string>();
    const visitedParents = new Set<string>();

    function addRecords(records: PayanarssType[]) {
        for (const record of records) {
            if (
                !record ||
                typeof record.Id !== "string" ||
                typeof record.ParentId !== "string"
            ) {
                throw new Error("Invalid PayanarssType record.");
            }

            if (!loadedIds.has(record.Id)) {
                loadedIds.add(record.Id);
                allTypes.push(record);
            }
        }
    }

    addRecords(rootTypes);

    async function loadChildren(parentId: string): Promise<void> {
        if (
            !isValidId(parentId) ||
            visitedParents.has(parentId)
        ) {
            return;
        }

        visitedParents.add(parentId);

        const children = await readJsonArray(
            path.join(DATA_DIR, `${parentId}.json`)
        );

        addRecords(children);

        for (const child of children) {
            if (child.Id !== child.ParentId) {
                await loadChildren(child.Id);
            }
        }
    }

    for (const root of rootTypes) {
        if (root.Id === root.ParentId) {
            await loadChildren(root.Id);
        }
    }

    return allTypes;
}

// READ REQUEST BODY
async function readRequestBody(
    req: IncomingMessage
): Promise<string> {
    let body = "";
    let size = 0;

    for await (const chunk of req) {
        size += Buffer.byteLength(chunk);

        if (size > 20 * 1024 * 1024) {
            throw new Error("Request body exceeds 20 MB.");
        }

        body += chunk.toString();
    }

    return body;
}

// HTTP SERVER
const server = http.createServer(
    async (req, res) => {
        if (req.method === "OPTIONS") {
            return sendResponse(res, 204, {});
        }

        try {
            await mkdir(DATA_DIR, { recursive: true });

            // SAVE API
            if (
                req.method === "POST" &&
                req.url === "/api/save-types"
            ) {
                const body = await readRequestBody(req);
                const parsed = JSON.parse(body || "{}");

                const result = await saveTypes(parsed.types);

                return sendResponse(res, 200, {
                    success: true,
                    ...result
                });
            }

            // LOAD API
            if (
                req.method === "GET" &&
                req.url === "/api/load-types"
            ) {
                const types = await loadAllTypes();

                return sendResponse(res, 200, {
                    success: true,
                    types,
                    count: types.length
                });
            }

            return sendResponse(res, 404, {
                success: false,
                error: "API endpoint not found."
            });

        } catch (error) {
            console.error("PayanarssType server error:", error);

            return sendResponse(res, 500, {
                success: false,
                error: error instanceof Error
                    ? error.message
                    : "Internal server error."
            });
        }
    }
);

server.listen(PORT, () => {
    console.log(
        `PayanarssType server running at http://localhost:${PORT}`
    );

    console.log(`Data directory: ${DATA_DIR}`);
});
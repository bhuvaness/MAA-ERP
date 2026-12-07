// src/utils/inheritance.ts
//
// Table inheritance in PayanarssType.
//
//   BaseUser                         <- the table that inherits
//     Name           (String)
//     Inherits       (InheritTableType)    <- the "Inherit" node
//       Inherits Uniqueidentifier.Id  (UniqueIdentifierTable)  <- the base table, picked in "Select Type"
//
// When a base table (UniqueIdentifierTable) is picked for a child of an Inherit
// node, every column of that base table is added to the table that owns the
// Inherit node (BaseUser).

import type { PayanarssType } from "@/types/PayanarssType";

const isRoot = (type: PayanarssType) => type.Id === type.ParentId;

// An Inherit node is a record whose PayanarssType is an "Inherit..." category
// (InheritTableType), e.g. the "Inherits" record under BaseUser. The category
// itself (InheritTableType, a root) is not an Inherit node.
export function isInheritNode(type: PayanarssType, types: PayanarssType[]): boolean {
    if (isRoot(type) || type.Id === type.PayanarssTypeId) return false;

    const category = types.find((t) => t.Id === type.PayanarssTypeId);
    return !!category && category.Name.trim().toLowerCase().startsWith("inherit");
}

// Where the inherited columns go: the table that owns the Inherit node.
// `parentType` is the node whose children are being edited. Returns null when
// that node is not an Inherit node (or has no real owner), so nothing happens.
export function resolveInheritTarget(
    parentType: PayanarssType | null,
    types: PayanarssType[]
): PayanarssType | null {
    if (!parentType || !isInheritNode(parentType, types)) return null;

    const owner = types.find((t) => t.Id === parentType.ParentId);
    return owner && !isRoot(owner) ? owner : null;
}

// All columns of a base table: its own columns plus those it inherits itself
// (so BaseUser -> AuditControlTable -> UniqueIdentifierTable brings both
// tables' columns). Inherit nodes are not columns. Guards against cycles.
export function collectInheritableColumns(
    baseTypeId: string,
    types: PayanarssType[],
    visited: Set<string> = new Set()
): PayanarssType[] {
    if (visited.has(baseTypeId)) return [];
    visited.add(baseTypeId);

    const children = types.filter((t) => t.ParentId === baseTypeId && t.Id !== baseTypeId);
    const columns: PayanarssType[] = [];

    // 1. columns that the base table inherits from its own base tables
    for (const node of children.filter((c) => isInheritNode(c, types))) {
        for (const reference of types.filter((t) => t.ParentId === node.Id && t.Id !== node.Id)) {
            columns.push(...collectInheritableColumns(reference.PayanarssTypeId, types, visited));
        }
    }

    // 2. its own columns
    columns.push(...children.filter((c) => !isInheritNode(c, types)));
    return columns;
}

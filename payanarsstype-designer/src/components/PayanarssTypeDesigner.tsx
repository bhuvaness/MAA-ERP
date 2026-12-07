import { useState, useMemo, useCallback, useEffect } from "react";
import { Loader2 } from "lucide-react";
import { usePayanarssTypes } from "@/hooks/usePayanarssTypes";
import { PayanarssType, ROOT_TYPE_IDS } from "@/types/PayanarssType";
import { Header } from "./designer/Header";
import { TreeSidebar } from "./designer/TreeSidebar";
import { TypeEditor } from "./designer/TypeEditor";
import { AIPromptBar } from "./designer/AIPromptBar";
import { TableView } from "./designer/TableView";
import { Breadcrumb } from "./designer/Breadcrumb";
import { toast } from "@/hooks/use-toast";
import { collectInheritableColumns } from "@/utils/inheritance";
import { generateTypes, GeneratedField, PayanarssTypeSummary } from "@/services/aiService";

export function PayanarssTypeDesigner() {
    const {
        types,
        loading,
        error,
        expandedNodes,
        selectableTypes,
        getChildren,
        getTypeById,
        getTypeName,
        toggleNode,
        expandPathTo,
        addType,
        updateType,
        deleteType,
        deleteChildren,
        importTypes,
        hasChildren,
        getDescendantCount,
        isTypeOf,
    } = usePayanarssTypes();

    // Current selected/active parent ID (what's shown in main content)
    const [selectedParentId, setSelectedParentId] = useState<string | null>(null);

    // Table View (Excel-style grid of the current type's children)
    const [tableViewOpen, setTableViewOpen] = useState(false);

    // Close the table view whenever the user navigates to another type
    useEffect(() => {
        setTableViewOpen(false);
    }, [selectedParentId]);

    // Get current parent type
    const currentParent = useMemo(() => {
        return selectedParentId ? getTypeById(selectedParentId) : null;
    }, [selectedParentId, getTypeById]);

    // Get children of current parent
// Get children of current parent
const currentChildren = useMemo(() => {
    if (!selectedParentId) {
        // Root level: load ALL root types
        return types.filter((t) => t.Id === t.ParentId);
    }

    return getChildren(selectedParentId);
}, [selectedParentId, types, getChildren]);

    // Build breadcrumb path
    const breadcrumbPath = useMemo(() => {
        const path: PayanarssType[] = [];
        let currentId = selectedParentId;

        while (currentId) {
            const type = getTypeById(currentId);
            if (!type) break;

            path.unshift(type);

            if (type.Id === type.ParentId) break; // Root reached
            currentId = type.ParentId;
        }

        return path;
    }, [selectedParentId, getTypeById]);

    // Handle selecting a node from the tree
    const handleTreeSelect = useCallback(
        (id: string) => {
            setSelectedParentId(id);
            expandPathTo(id);
        },
        [expandPathTo]
    );

    // Handle navigating to children from the table
    const handleNavigateToChildren = useCallback(
        (id: string) => {
            setSelectedParentId(id);
            expandPathTo(id);
        },
        [expandPathTo]
    );

    // Handle breadcrumb navigation
    const handleBreadcrumbNavigate = useCallback((id: string | null) => {
        setSelectedParentId(id);
    }, []);

    // Handle adding new type
    const handleAddType = useCallback(() => {
        const parentId = selectedParentId || "";
        const newType = addType(parentId, "NewType");
        toast({
            title: "Type Created",
            description: `New type "${newType.Name}" has been created.`,
        });
    }, [selectedParentId, addType]);

    // Add every column of the selected base type (including the columns the base
    // type inherits itself) to the table that inherits it. Triggered when a type is
    // selected for a row under an "Inherit" node; derivedTypeId is the table that
    // owns that Inherit node (e.g. BaseUser).
    const handleAddInheritedFields = useCallback(
        (baseTypeId: string, derivedTypeId: string) => {
            const baseFields = collectInheritableColumns(baseTypeId, types);

            const existingNames = new Set(
                types
                    .filter(
                        (type) =>
                            type.ParentId === derivedTypeId &&
                            type.Id !== derivedTypeId
                    )
                    .map((type) => type.Name.trim().toLowerCase())
            );

            let addedCount = 0;

            for (const field of baseFields) {
                const normalizedName = field.Name.trim().toLowerCase();

                if (existingNames.has(normalizedName)) {
                    continue;
                }

                addType(derivedTypeId, field.Name, {
                    description: field.Description || undefined,
                    payanarssTypeId: field.PayanarssTypeId,
                });

                existingNames.add(normalizedName);
                addedCount++;
            }

            if (addedCount > 0) {
                toast({
                    title: "Inherited Fields Added",
                    description: `${addedCount} column${addedCount === 1 ? "" : "s"} from "${getTypeName(baseTypeId)}" added to "${getTypeName(derivedTypeId)}".`,
                });
            }
        },
        [types, addType, getTypeName]
    );

    // Handle editing type
    const handleEditType = useCallback(
        (updates: Partial<PayanarssType> & { Id: string }) => {
            updateType(updates.Id, updates);
            toast({
                title: "Type Updated",
                description: "Changes have been saved.",
            });
        },
        [updateType]
    );

    // Handle deleting type
    const handleDeleteType = useCallback(
        (id: string) => {
            deleteType(id);
            if (selectedParentId === id) {
                setSelectedParentId(null);
            }
            toast({
                title: "Type Deleted",
                description: "The type and its children have been removed.",
                variant: "destructive",
            });
        },
        [deleteType, selectedParentId]
    );

    // Handle importing types from uploaded JSON
    const handleImportTypes = useCallback(
        (incoming: PayanarssType[]) => {
            const count = importTypes(incoming, selectedParentId || undefined);
            toast({
                title: "JSON Imported",
                description: `Added ${count} types with original hierarchy.`,
            });
        },
        [selectedParentId, importTypes]
    );

    // Handle deleting all children of current parent
    const handleDeleteChildren = useCallback(() => {
        if (!selectedParentId) return;
        const count = deleteChildren(selectedParentId);
        toast({
            title: "Children Deleted",
            description: `Removed ${count} descendant${count !== 1 ? "s" : ""} from "${currentParent?.Name}".`,
            variant: "destructive",
        });
    }, [selectedParentId, deleteChildren, currentParent?.Name]);

    // Resolve human-readable type name for the current parent
    const currentParentTypeName = useMemo(() => {
        if (!currentParent) return undefined;
        const typeIdToName: Record<string, string> = {
            [ROOT_TYPE_IDS.VALUE_TYPE]:        "ValueType",
            [ROOT_TYPE_IDS.TABLE_TYPE]:        "TableType",
            [ROOT_TYPE_IDS.CHILD_TABLE_TYPE]:  "ChildTableType",
            [ROOT_TYPE_IDS.LOOKUP_TYPE]:       "LookupType",
            [ROOT_TYPE_IDS.GROUP_TYPE]:        "GroupType",
            [ROOT_TYPE_IDS.ATTRIBUTE_TYPE]:    "AttributeType",
            [ROOT_TYPE_IDS.BUSINESS_USE_CASE]: "BusinessUseCase",
            [ROOT_TYPE_IDS.BUSINESS_MODULES]:  "BusinessModules",
            [ROOT_TYPE_IDS.BUSINESS_SOLUTIONS]:"BusinessSolutions",
        };
        return typeIdToName[currentParent.PayanarssTypeId] ?? "Unknown";
    }, [currentParent]);

    // Handle AI prompt - passes parent name, parent type, AND focused context subtree
    const handleAIGenerate = useCallback(
        async (prompt: string): Promise<GeneratedField[]> => {
            // Build focused context: ancestors path + current node + its existing children only
            // This avoids exceeding token limits while still giving Claude relevant structure
            const contextNodes: PayanarssTypeSummary[] = [];
            const seen = new Set<string>();

            const addNode = (t: PayanarssType) => {
                if (seen.has(t.Id)) return;
                seen.add(t.Id);
                contextNodes.push({
                    Id: t.Id,
                    ParentId: t.ParentId,
                    Name: t.Name,
                    PayanarssTypeId: t.PayanarssTypeId,
                    Description: t.Description,
                });
            };

            // 1. Walk ancestors from current parent up to root
            let cursor = currentParent ?? null;
            while (cursor) {
                addNode(cursor);
                if (cursor.Id === cursor.ParentId) break; // root node
                cursor = types.find((t) => t.Id === cursor!.ParentId) ?? null;
            }

            // 2. Add siblings of current parent (children of its parent)
            if (currentParent) {
                types
                    .filter((t) => t.ParentId === currentParent.ParentId && t.Id !== currentParent.Id)
                    .forEach(addNode);
            }

            // 3. Add existing children of current parent (so Claude avoids duplicates)
            if (currentParent) {
                types
                    .filter((t) => t.ParentId === currentParent.Id && t.Id !== currentParent.Id)
                    .forEach(addNode);
            }

            return await generateTypes(prompt, currentParent?.Name, currentParentTypeName, contextNodes);
        },
        [currentParent, currentParentTypeName, types]
    );

    // Handle generated fields from AI — supports nested children
    const handleFieldsGenerated = useCallback(
        (fields: GeneratedField[]) => {
            const parentId = selectedParentId || "";

            // Map AI type names to actual PayanarssTypeId values
            const typeNameToId: Record<string, string> = {
                GroupType:        ROOT_TYPE_IDS.GROUP_TYPE,
                TableType:        ROOT_TYPE_IDS.TABLE_TYPE,
                ChildTableType:   ROOT_TYPE_IDS.CHILD_TABLE_TYPE,
                LookupType:       ROOT_TYPE_IDS.LOOKUP_TYPE,
                ValueType:        ROOT_TYPE_IDS.VALUE_TYPE,
                AttributeType:    ROOT_TYPE_IDS.ATTRIBUTE_TYPE,
                BusinessUseCase:  ROOT_TYPE_IDS.BUSINESS_USE_CASE,
                BusinessModules:  ROOT_TYPE_IDS.BUSINESS_MODULES,
                BusinessSolutions: ROOT_TYPE_IDS.BUSINESS_SOLUTIONS,
            };

            // Recursively create a field and all its children
            const createNode = (field: GeneratedField, nodeParentId: string): number => {
                const payanarssTypeId = typeNameToId[field.type] || ROOT_TYPE_IDS.VALUE_TYPE;
                const created = addType(nodeParentId, field.name, {
                    description: field.description,
                    payanarssTypeId,
                });
                let count = 1;
                if (field.children && field.children.length > 0) {
                    for (const child of field.children) {
                        count += createNode(child, created.Id);
                    }
                }
                return count;
            };

            let totalCreated = 0;
            for (const field of fields) {
                totalCreated += createNode(field, parentId);
            }

            toast({
                title: "Types Generated by Claude AI",
                description: `Created ${totalCreated} node${totalCreated !== 1 ? "s" : ""} with correct hierarchy.`,
            });
        },
        [selectedParentId, addType]
    );

    // Open the Excel-style table view for the current type
    const handleOpenTableView = useCallback(() => {
        if (!currentParent) {
            toast({
                title: "Select a type first",
                description: "Open a type from the tree, then choose Table View to see its columns.",
            });
            return;
        }
        setTableViewOpen(true);
    }, [currentParent]);

    const handleExportJsonHierarchy = useCallback(() => {
    if (!currentParent) {
        toast({
            title: "Select a type first",
            description: "Select a type to export its hierarchy.",
        });
        return;
    }

    const hierarchy: PayanarssType[] = [];
    const visited = new Set<string>();

    const collectRecursively = (parentId: string) => {
        const children = types.filter(
            (t) => t.ParentId === parentId && t.Id !== t.ParentId
        );

        for (const child of children) {
            if (visited.has(child.Id)) continue;

            visited.add(child.Id);
            hierarchy.push(child);

            collectRecursively(child.Id);
        }
    };

    // Include selected parent first
    hierarchy.push(currentParent);
    visited.add(currentParent.Id);

    // Include all descendants at every level
    collectRecursively(currentParent.Id);

    const blob = new Blob(
        [JSON.stringify(hierarchy, null, 2)],
        { type: "application/json" }
    );

    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");

    link.href = url;
    link.download = `${currentParent.Name}_Hierarchy.json`;
    link.click();

    URL.revokeObjectURL(url);

    toast({
        title: "Hierarchy Exported",
        description: `Exported ${hierarchy.length} records across all levels.`,
    });
}, [currentParent, types]);

    // Navigate home
    const handleNavigateHome = useCallback(() => {
        setSelectedParentId(null);
    }, []);

    if (loading) {
        return (
            <div className="h-screen flex items-center justify-center bg-background">
                <div className="flex flex-col items-center gap-3">
                    <Loader2 className="w-8 h-8 animate-spin text-primary" />
                    <p className="text-muted-foreground">Loading types...</p>
                </div>
            </div>
        );
    }

    if (error) {
        return (
            <div className="h-screen flex items-center justify-center bg-background">
                <div className="text-center">
                    <h2 className="text-xl font-semibold text-destructive mb-2">
                        Error Loading Data
                    </h2>
                    <p className="text-muted-foreground">{error}</p>
                </div>
            </div>
        );
    }

    return (
        <div className="h-screen flex flex-col bg-background">
            {/* Header */}
            <Header onNavigateHome={handleNavigateHome} />

            {/* Main Layout */}
            <div className="flex-1 flex min-h-0">
                {/* Left Sidebar - Tree Navigation */}
                <TreeSidebar
                    selectedId={selectedParentId}
                    expandedNodes={expandedNodes}
                    onSelect={handleTreeSelect}
                    onToggle={toggleNode}
                    hasChildren={hasChildren}
                    getChildren={getChildren}
                    onDelete={handleDeleteType}
                />

                {/* Main Content Area */}
                <main className="flex-1 flex flex-col min-h-0 min-w-0">
                    {/* Breadcrumb */}
                    <Breadcrumb
                        path={breadcrumbPath}
                        onNavigate={handleBreadcrumbNavigate}
                    />

                    {/* Type Editor */}
                    <TypeEditor
                        parentType={currentParent || null}
                        children={currentChildren}
                        selectableTypes={selectableTypes}
                        getTypeName={getTypeName}
                        onAddType={handleAddType}
                        onAddInheritedFields={handleAddInheritedFields}
                        onEditType={handleEditType}
                        onDeleteType={handleDeleteType}
                        onImportTypes={handleImportTypes}
                        onDeleteChildren={handleDeleteChildren}
                        onNavigateToChildren={handleNavigateToChildren}
                        isTypeOf={isTypeOf}
                        onOpenTableView={handleOpenTableView}
                        onExportJsonHierarchy={handleExportJsonHierarchy}
                    />

                    {/* AI Prompt Bar - Fixed at bottom of main content */}
                    <AIPromptBar
                        onGenerate={handleAIGenerate}
                        onFieldsGenerated={handleFieldsGenerated}
                        parentName={currentParent?.Name}
                    />
                </main>
            </div>

            {/* Table View - Excel-style grid; keyed so each type keeps its own rows */}
            {tableViewOpen && currentParent && (
                <TableView
                    key={currentParent.Id}
                    parentType={currentParent}
                    columns={currentChildren}
                    types={types}
                    getTypeName={getTypeName}
                    onClose={() => setTableViewOpen(false)}
                />
            )}
        </div>
    );
}

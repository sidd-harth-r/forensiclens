import { useState } from "react";
import { Archive, Trash2, ShieldAlert } from "lucide-react";
import type { CaseLegalProvisionItem } from "../../types/legal";
import { Dialog } from "../ui/Dialog";
import { Button } from "../ui/Button";
import { Notice } from "../common/Notice";

export interface DeleteProvisionDialogProps {
  open: boolean;
  onClose: () => void;
  item: CaseLegalProvisionItem | null;
  onConfirm: (mappingId: string, archiveOnly: boolean) => Promise<void> | void;
  loading?: boolean;
}

/**
 * Confirmation dialog for archiving or permanently removing a case-mapped provision.
 * Defaults to soft-archival (archiveOnly=true) to preserve audit trails.
 */
export function DeleteProvisionDialog({
  open,
  onClose,
  item,
  onConfirm,
  loading = false,
}: DeleteProvisionDialogProps) {
  const [archiveOnly, setArchiveOnly] = useState(true);

  if (!item) return null;

  const handleConfirm = async () => {
    await onConfirm(item.mappingId, archiveOnly);
  };

  return (
    <Dialog
      open={open}
      onClose={onClose}
      size="md"
      dismissible={!loading}
      title={archiveOnly ? "Archive Case Legal Mapping" : "Permanently Delete Legal Mapping"}
      description={`Section ${item.section} — ${item.act}`}
      footer={
        <div className="flex w-full items-center justify-end gap-2">
          <Button variant="ghost" size="sm" onClick={onClose} disabled={loading}>
            Cancel
          </Button>
          <Button
            variant={archiveOnly ? "secondary" : "destructive"}
            size="sm"
            loading={loading}
            onClick={handleConfirm}
            data-autofocus
          >
            {archiveOnly ? (
              <>
                <Archive className="h-3.5 w-3.5" aria-hidden="true" />
                Archive Mapping
              </>
            ) : (
              <>
                <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                Permanently Delete
              </>
            )}
          </Button>
        </div>
      }
    >
      <div className="space-y-4">
        {/* Provision summary */}
        <div className="rounded border border-border-subtle bg-surface-subtle p-3 text-xs">
          <p className="font-semibold text-text-primary">{item.title}</p>
          <p className="mt-1 font-mono text-2xs text-text-muted">Mapping ID: {item.mappingId}</p>
        </div>

        {/* Removal option selector */}
        <div className="space-y-2">
          <label className="block text-xs font-semibold text-text-primary">Action Type</label>

          <label className="flex cursor-pointer items-start gap-3 rounded-md border border-border bg-surface p-3 transition-colors hover:bg-surface-subtle">
            <input
              type="radio"
              name="deleteAction"
              checked={archiveOnly}
              onChange={() => setArchiveOnly(true)}
              className="mt-0.5 text-accent focus:ring-accent"
            />
            <div className="min-w-0 flex-1">
              <span className="text-xs font-semibold text-text-primary">
                Archive mapping (Recommended)
              </span>
              <p className="mt-0.5 text-2xs text-text-muted">
                Changes mapping status to ARCHIVED. Preserves examiner evaluations, linked evidence,
                and complete forensic audit trail in the case database.
              </p>
            </div>
          </label>

          <label className="flex cursor-pointer items-start gap-3 rounded-md border border-border bg-surface p-3 transition-colors hover:bg-surface-subtle">
            <input
              type="radio"
              name="deleteAction"
              checked={!archiveOnly}
              onChange={() => setArchiveOnly(false)}
              className="mt-0.5 text-status-danger focus:ring-status-danger"
            />
            <div className="min-w-0 flex-1">
              <span className="text-xs font-semibold text-status-danger">
                Permanently delete mapping
              </span>
              <p className="mt-0.5 text-2xs text-text-muted">
                Hard deletes this mapping, all associated element evaluations, and all evidence links.
                Cannot be undone.
              </p>
            </div>
          </label>
        </div>

        {/* Destructive Warning if permanent delete selected */}
        {!archiveOnly && (
          <Notice tone="danger" icon={<ShieldAlert className="h-4 w-4" />} title="Irreversible Action">
            Permanent deletion will remove all evaluation history and linked evidence associations
            for this provision. To preserve evidentiary chain-of-custody, consider Archiving instead.
          </Notice>
        )}
      </div>
    </Dialog>
  );
}

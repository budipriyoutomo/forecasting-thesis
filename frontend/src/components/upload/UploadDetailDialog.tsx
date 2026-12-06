"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { TriangleAlert } from "lucide-react";
import { useMemo } from "react";

import { DataTable } from "@/components/common/DataTable";
import { TableSkeleton } from "@/components/common/TableSkeleton";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { formatDateTime, formatNumber, formatPeriodLabel } from "@/lib/format";
import { useUploadRows } from "@/hooks/useUploads";
import type { UploadDemandRow, UploadRowsData } from "@/types/upload";

interface Props {
  /** Sesi upload yang dibuka; null = dialog tertutup. */
  sessionId: string | null;
  onClose: () => void;
}

// Detail data demand satu upload (7 Des 2026): status validasi, peringatan,
// dan SELURUH baris yang tersimpan di demand_history — bukan hanya preview.
export function UploadDetailDialog({ sessionId, onClose }: Props) {
  const { data, isPending, isError, error } = useUploadRows(sessionId);

  return (
    <Dialog open={sessionId !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-4xl">
        <DialogHeader>
          <DialogTitle>{data?.file_name ?? "Detail data demand"}</DialogTitle>
          <DialogDescription>
            Data demand yang tersimpan dari upload ini beserta hasil validasinya.
          </DialogDescription>
        </DialogHeader>

        {isPending ? (
          <TableSkeleton columns={5} rows={5} />
        ) : isError ? (
          <Alert variant="destructive">
            <AlertDescription>{error.message || "Gagal memuat detail upload."}</AlertDescription>
          </Alert>
        ) : (
          <UploadDetailBody data={data} />
        )}
      </DialogContent>
    </Dialog>
  );
}

function periodRange(rows: UploadDemandRow[]): string | null {
  if (rows.length === 0) return null;
  const periods = rows.map((r) => r.period).sort();
  return `${formatPeriodLabel(periods[0])} – ${formatPeriodLabel(periods[periods.length - 1])}`;
}

function UploadDetailBody({ data }: { data: UploadRowsData }) {
  const range = periodRange(data.rows);
  const unregistered = new Set(data.rows.filter((r) => !r.is_registered).map((r) => r.product_code));

  const columns = useMemo<ColumnDef<UploadDemandRow>[]>(
    () => [
      {
        accessorKey: "product_code",
        header: "Kode produk",
        cell: ({ row }) => (
          <span className="flex items-center gap-2">
            <span className="font-medium">{row.original.product_code}</span>
            {!row.original.is_registered && <Badge variant="outline">Belum terdaftar</Badge>}
          </span>
        ),
      },
      {
        accessorKey: "period",
        header: "Periode",
        cell: ({ row }) => formatPeriodLabel(row.original.period),
      },
      {
        accessorKey: "forecast_existing",
        header: "Forecast existing",
        cell: ({ row }) => (
          <span className="tabular-nums">{formatNumber(row.original.forecast_existing)}</span>
        ),
      },
      {
        accessorKey: "planning",
        header: "Planning",
        cell: ({ row }) => <span className="tabular-nums">{formatNumber(row.original.planning)}</span>,
      },
      {
        accessorKey: "actual",
        header: "Actual",
        cell: ({ row }) => <span className="tabular-nums">{formatNumber(row.original.actual)}</span>,
      },
    ],
    [],
  );

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <Badge variant={data.status === "validated" ? "secondary" : "outline"}>{data.status}</Badge>
        <Badge variant="secondary">{formatNumber(data.n_rows)} baris</Badge>
        <Badge variant="secondary">{formatNumber(data.n_products_detected)} produk</Badge>
        {range && <Badge variant="secondary">{range}</Badge>}
        {unregistered.size > 0 && (
          <Badge variant="outline">{formatNumber(unregistered.size)} kode belum terdaftar</Badge>
        )}
        <span className="text-muted-foreground">Diunggah {formatDateTime(data.created_at)}</span>
      </div>

      {data.warnings.length > 0 && (
        <Alert>
          <TriangleAlert className="size-4" />
          <AlertTitle>Peringatan validasi</AlertTitle>
          <AlertDescription>
            <ul className="list-inside list-disc">
              {data.warnings.map((w, i) => (
                <li key={i}>{w}</li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      )}

      <DataTable
        columns={columns}
        data={data.rows}
        searchColumn="product_code"
        searchPlaceholder="Cari kode produk…"
        pageSize={12}
        emptyMessage="Tidak ada baris demand tersimpan untuk upload ini."
      />
    </div>
  );
}

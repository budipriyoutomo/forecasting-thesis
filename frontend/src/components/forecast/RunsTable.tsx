"use client";

import type { ColumnDef } from "@tanstack/react-table";
import Link from "next/link";
import { useMemo } from "react";

import { DataTable } from "@/components/common/DataTable";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { formatDateTime } from "@/lib/format";
import { runStatus } from "@/lib/status";
import type { ForecastRunListItem } from "@/types/forecast";

const EXOG_PREVIEW = 2;

// Satu run bisa memakai 20+ variabel: tampilkan beberapa, daftar lengkap di popover.
function ExternalVariablesCell({ codes }: { codes?: string[] }) {
  if (!codes) return "—";
  if (codes.length === 0) return <span className="text-sm text-muted-foreground">Tidak ada</span>;
  return (
    <span className="flex flex-col items-start">
      <span className="whitespace-nowrap font-mono text-xs">{codes.slice(0, EXOG_PREVIEW).join(", ")}</span>
      {codes.length > EXOG_PREVIEW && (
        <Popover>
          <PopoverTrigger asChild>
            <Button
              variant="link"
              size="sm"
              className="h-auto p-0 text-xs"
              aria-label={`Lihat semua ${codes.length} variabel eksternal`}
            >
              +{codes.length - EXOG_PREVIEW} lainnya
            </Button>
          </PopoverTrigger>
          <PopoverContent align="start" className="max-h-72 overflow-y-auto">
            <p className="mb-2 text-sm font-medium">{codes.length} variabel eksternal dipakai</p>
            <ul className="flex flex-col gap-1 font-mono text-xs">
              {codes.map((code) => (
                <li key={code}>{code}</li>
              ))}
            </ul>
          </PopoverContent>
        </Popover>
      )}
    </span>
  );
}

// CR v3.6 §1 — daftar run (semua role, terbaru dulu).
export function RunsTable({ runs }: { runs: ForecastRunListItem[] }) {
  const columns = useMemo<ColumnDef<ForecastRunListItem>[]>(
    () => [
      {
        accessorKey: "created_at",
        header: "Tanggal",
        cell: ({ row }) => <span className="whitespace-nowrap">{formatDateTime(row.original.created_at)}</span>,
      },
      { accessorKey: "created_by", header: "Dibuat oleh", cell: ({ row }) => row.original.created_by ?? "—" },
      {
        accessorKey: "horizon",
        header: "Horizon",
        cell: ({ row }) => <span className="tabular-nums">{row.original.horizon} bulan</span>,
      },
      {
        accessorKey: "n_products",
        header: "Produk",
        cell: ({ row }) => {
          const r = row.original;
          if (r.n_products == null) return "—";
          return (
            <span className="flex flex-col tabular-nums">
              {r.n_products}
              <span className="text-xs text-muted-foreground">
                {r.n_completed ?? 0} berhasil · {r.n_failed ?? 0} gagal
              </span>
            </span>
          );
        },
      },
      {
        accessorKey: "status",
        header: "Status",
        cell: ({ row }) => {
          const s = runStatus(row.original.status);
          return <Badge variant={s.variant}>{s.label}</Badge>;
        },
      },
      {
        accessorKey: "n_pending_selection",
        header: "Pemilihan metode",
        cell: ({ row }) => {
          const n = row.original.n_pending_selection;
          if (n == null) return "—";
          return n > 0 ? <Badge variant="warning">{n} belum dipilih</Badge> : <span className="text-sm">Lengkap</span>;
        },
      },
      {
        accessorKey: "has_planning",
        header: "Perencanaan",
        cell: ({ row }) =>
          row.original.has_planning ? (
            <Badge variant="success">Sudah</Badge>
          ) : (
            <span className="text-sm text-muted-foreground">Belum</span>
          ),
      },
      {
        id: "external_variables",
        accessorFn: (r) => r.external_variables?.length ?? 0,
        header: "Variabel eksternal",
        cell: ({ row }) => <ExternalVariablesCell codes={row.original.external_variables} />,
      },
      {
        id: "actions",
        header: "Aksi",
        enableSorting: false,
        cell: ({ row }) => (
          <Button asChild size="sm" variant="outline">
            <Link href={`/forecast/runs/${row.original.run_id}`} aria-label={`Buka run ${row.original.run_id.slice(0, 8)}`}>
              Buka
            </Link>
          </Button>
        ),
      },
    ],
    [],
  );

  return <DataTable columns={columns} data={runs} pageSize={20} emptyMessage="Belum ada forecast run." />;
}

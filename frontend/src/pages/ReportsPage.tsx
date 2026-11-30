import React, { useEffect, useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Download, Printer } from 'lucide-react';
import { reportsApi, vceApi, formatINR } from '../api/client';
import { ReportData } from '../types';
import { Skeleton } from '../components/common/Skeleton';
import { Button } from '../components/common/Button';
import { Badge } from '../components/common/Badge';
import { EmptyState } from '../components/common/EmptyState';
import { ErrorState } from '../components/common/ErrorState';
import { Pagination } from '../components/common/Pagination';

const PAGE_SIZE = 30;

const isAmountColumn = (col: string) =>
  col.includes('amount') ||
  col.includes('fee') ||
  col.includes('profit') ||
  col.includes('revenue') ||
  col.includes('expense') ||
  col.includes('share') ||
  col.includes('commission') ||
  col.includes('balance') ||
  col.includes('pending');

export const ReportsPage: React.FC = () => {
  const [reportType, setReportType] = useState('revenue');
  const [preset, setPreset] = useState('this_month');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [page, setPage] = useState(1);

  const { data: profile } = useQuery({
    queryKey: ['vce-profile'],
    queryFn: () => vceApi.getProfile(),
  });

  const { data: report, isLoading, isError, error, refetch } = useQuery<ReportData>({
    queryKey: ['reports', reportType, preset, startDate, endDate],
    queryFn: () => reportsApi.get(reportType, preset, startDate, endDate),
    placeholderData: (previousData) => previousData,
  });

  useEffect(() => {
    setPage(1);
  }, [reportType, preset, startDate, endDate]);

  const handlePrint = () => window.print();

  const handleExportCSV = () => {
    if (!report || !report.rows || report.rows.length === 0) return;
    const cols = report.columns || Object.keys(report.rows[0]);
    const headers = cols.join(',');
    const csvRows = report.rows.map((r) =>
      cols.map((col) => `"${String(r[col] !== undefined ? r[col] : '').replace(/"/g, '""')}"`).join(',')
    );

    const csvContent = 'data:text/csv;charset=utf-8,' + [headers, ...csvRows].join('\n');
    const link = document.createElement('a');
    link.setAttribute('href', encodeURI(csvContent));
    link.setAttribute('download', `VCE_Report_${reportType}_${new Date().toISOString().split('T')[0]}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  const rows = report?.rows || [];
  const columns = report?.columns || (rows.length > 0 ? Object.keys(rows[0]) : []);

  const paginatedRows = useMemo(() => {
    const start = (page - 1) * PAGE_SIZE;
    return rows.slice(start, start + PAGE_SIZE);
  }, [rows, page]);

  return (
    <>
      <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px', marginBottom: '16px' }}>
        <Button
          id="btn-export-csv"
          variant="secondary"
          size="sm"
          icon={<Download size={14} />}
          onClick={handleExportCSV}
          disabled={rows.length === 0}
        >
          Export CSV
        </Button>
        <Button
          id="btn-print-report"
          variant="secondary"
          size="sm"
          icon={<Printer size={14} />}
          onClick={handlePrint}
          title="Print or Save as PDF (Ctrl+P)"
        >
          Print / Save PDF
        </Button>
      </div>

      <div className="print-only-header">
        <div className="print-header-top">
          <div>
            <h1 className="print-header-title">ગુજરાત સરકાર • પંચાયત, ગ્રામ ગૃહનિર્માણ અને ગ્રામ વિકાસ વિભાગ</h1>
            <div className="print-header-sub" id="print-statement-sub">
              e-Gram Vishwagram Project — Official Financial Audit Statement
            </div>
          </div>
          <div style={{ textAlign: 'right' }}>
            <div style={{ fontSize: '11pt', fontWeight: 800, color: '#111827' }} id="print-statement-title">
              {report?.title || 'Financial Audit Statement'}
            </div>
            <div style={{ fontSize: '8pt', color: '#4b5563' }} id="print-statement-period">
              Period: {preset}
            </div>
          </div>
        </div>
        <div className="print-header-meta">
          <span>
            Gram Panchayat: {profile?.gram_panchayat || 'Pali'} | Taluka: {profile?.taluka || 'Pali'} | District: {profile?.district || 'Gandhinagar'}
          </span>
          <span>
            Center ID: {profile?.center_id || 'GJ-1234'} | VCE: {profile?.vce_name || 'VCE Operator'}
          </span>
        </div>
      </div>

      <div className="card filter-bar-shell" style={{ marginBottom: '20px' }}>
        <div
          className="card-body"
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            gap: '14px',
            alignItems: 'flex-end',
            justifyContent: 'space-between',
          }}
        >
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '12px', alignItems: 'flex-end' }}>
            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label" htmlFor="report-type-select">
                Statement Type
              </label>
              <select
                id="report-type-select"
                className="form-select"
                value={reportType}
                onChange={(e) => setReportType(e.target.value)}
                style={{ width: '280px', fontWeight: 600 }}
              >
                <option value="revenue">Revenue Statement (આવક સ્ટેટમેન્ટ)</option>
                <option value="expense">Expense Statement (ખર્ચ સ્ટેટમેન્ટ)</option>
                <option value="profit">Cash Profit &amp; Loss (P&amp;L નફો-નુકસાન)</option>
                <option value="accrual_pnl">Accrual P&amp;L (Statutory Tax Report / 44ADA)</option>
                <option value="balance_sheet">Balance Sheet (નાણાકીય સ્થિતિ / Net Worth)</option>
                <option value="dept_claims">Govt Work Orders &amp; Claims (સરકારી ક્લેમ)</option>
                <option value="panchayat_share">Gram Panchayat Revenue Share</option>
                <option value="person_wise">Citizen Ledger (નાગરિક ખાતાવહી)</option>
                <option value="work_wise">Service / Applications Report</option>
                <option value="outstanding">Outstanding Udhar Register (બાકી ઉધાર)</option>
                <option value="payment_method">Payment Methods Breakdown</option>
              </select>
            </div>

            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label" htmlFor="report-preset-select">
                Period
              </label>
              <select
                id="report-preset-select"
                className="form-select"
                value={preset}
                onChange={(e) => setPreset(e.target.value)}
                style={{ width: '210px', fontWeight: 600 }}
              >
                <option value="this_month">This Month</option>
                <option value="this_fy">This Financial Year (FY)</option>
                <option value="last_fy">Previous FY</option>
                <option value="q1_fy">Q1 FY (Apr - Jun)</option>
                <option value="q2_fy">Q2 FY (Jul - Sep)</option>
                <option value="q3_fy">Q3 FY (Oct - Dec)</option>
                <option value="q4_fy">Q4 FY (Jan - Mar)</option>
                <option value="today">Today</option>
                <option value="yesterday">Yesterday</option>
                <option value="this_week">This Week</option>
                <option value="this_year">This Calendar Year</option>
                <option value="all">All Time</option>
                <option value="custom">Custom Date Range</option>
              </select>
            </div>

            {preset === 'custom' && (
              <div id="report-custom-date-box" style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                <input
                  type="date"
                  aria-label="Start date"
                  className="form-control font-tabular"
                  value={startDate}
                  onChange={(e) => setStartDate(e.target.value)}
                  style={{ width: '140px' }}
                />
                <span style={{ color: 'var(--text-subtle)' }}>–</span>
                <input
                  type="date"
                  aria-label="End date"
                  className="form-control font-tabular"
                  value={endDate}
                  onChange={(e) => setEndDate(e.target.value)}
                  style={{ width: '140px' }}
                />
              </div>
            )}
          </div>

          <Button variant="primary" onClick={() => refetch()}>
            Generate Report
          </Button>
        </div>
      </div>

      {isError && rows.length === 0 ? (
        <ErrorState
          title="Could not load financial report"
          message={(error as Error)?.message || 'Check your server connection and retry.'}
          onRetry={() => refetch()}
        />
      ) : (
        <div className="card">
          <div className="card-header">
            <h2 className="card-title" id="report-view-title">
              {report?.title || 'Statement Preview'}
            </h2>
            {(report as any)?.totals && (
              <Badge tone="revenue" shape="tag" className="font-tabular">
                <span id="report-total-badge">
                  Total: {formatINR((report as any).totals.amount || (report as any).totals.revenue || 0)}
                </span>
              </Badge>
            )}
          </div>

          <div className="table-container hide-on-mobile">
            <table className="data-table">
              <thead>
                <tr>
                  {columns.map((col, idx) => (
                    <th
                      scope="col"
                      key={idx}
                      style={{
                        textTransform: 'capitalize',
                        textAlign: isAmountColumn(col) ? 'right' : 'left',
                      }}
                    >
                      {col.replace(/_/g, ' ')}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody id="report-table-body">
                {isLoading && rows.length === 0 ? (
                  Array.from({ length: 6 }).map((_, rIdx) => (
                    <tr key={rIdx} className="skeleton-row" aria-hidden="true">
                      {(columns.length > 0 ? columns : Array.from({ length: 5 })).map((_, cIdx) => (
                        <td key={cIdx}>
                          <Skeleton width={cIdx === 0 ? '70%' : '80%'} height="14px" variant="text" />
                        </td>
                      ))}
                    </tr>
                  ))
                ) : paginatedRows.length === 0 ? (
                  <tr>
                    <td colSpan={columns.length || 5} style={{ padding: 0 }}>
                      <EmptyState
                        title="No records found"
                        description="Try selecting a different period or statement type."
                      />
                    </td>
                  </tr>
                ) : (
                  paginatedRows.map((row, rIdx) => (
                    <tr key={rIdx}>
                      {columns.map((col, cIdx) => {
                        const val = row[col];
                        const isAmt = isAmountColumn(col);

                        return (
                          <td
                            key={cIdx}
                            className={isAmt ? 'font-tabular' : ''}
                            style={{
                              textAlign: isAmt ? 'right' : 'left',
                              fontWeight: isAmt ? 600 : 400,
                            }}
                          >
                            {isAmt && typeof val === 'number'
                              ? formatINR(val)
                              : String(val !== undefined && val !== null ? val : '—')}
                          </td>
                        );
                      })}
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>

          {/* Mobile Adaptive Financial Report Cards */}
          <div className="report-mobile-card-list mobile-only">
            {isLoading && rows.length === 0 ? (
              Array.from({ length: 4 }).map((_, i) => (
                <div className="report-mobile-card" key={i} aria-hidden="true">
                  <Skeleton width="65%" height="15px" variant="text" />
                  <Skeleton width="40%" height="13px" variant="text" />
                </div>
              ))
            ) : paginatedRows.length === 0 ? (
              <EmptyState title="No records found" description="Try another period or statement type." />
            ) : (
              paginatedRows.map((row, rIdx) => {
                const primaryCol = columns[0];
                const amountCol = columns.find((c) => isAmountColumn(c) && typeof row[c] === 'number');
                const detailCols = columns.filter((c) => c !== primaryCol && c !== amountCol);

                return (
                  <div className="report-mobile-card" key={rIdx}>
                    <div className="report-mobile-card-header">
                      <span className="report-mobile-card-title">
                        {primaryCol ? String(row[primaryCol] ?? 'Record') : 'Record'}
                      </span>
                      {amountCol && (
                        <span className="report-mobile-card-amount font-tabular" style={{ color: 'var(--revenue-text)' }}>
                          {formatINR(row[amountCol])}
                        </span>
                      )}
                    </div>
                    {detailCols.map((col) => {
                      const val = row[col];
                      const isAmt = isAmountColumn(col);
                      return (
                        <div className="report-mobile-card-row" key={col}>
                          <span style={{ textTransform: 'capitalize' }}>{col.replace(/_/g, ' ')}</span>
                          <span className={isAmt ? 'font-tabular' : ''} style={{ color: 'var(--text-primary)', fontWeight: isAmt ? 600 : 400 }}>
                            {isAmt && typeof val === 'number' ? formatINR(val) : String(val ?? '—')}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                );
              })
            )}
          </div>

          <Pagination page={page} pageSize={PAGE_SIZE} totalItems={rows.length} onPageChange={setPage} />
        </div>
      )}

      <div className="print-only-signatures">
        <div className="print-sig-box">
          <div className="print-sig-title">વી.સી.ઈ. ની સહી (VCE Operator)</div>
          <div className="print-sig-sub">
            Certified that this financial audit statement accurately reflects e-Gram center records.
          </div>
        </div>
        <div className="print-sig-box">
          <div className="print-sig-title">તલાટી કમ મંત્રી સહી અને સિક્કો (Talati-cum-Mantri)</div>
          <div className="print-sig-sub">
            Verified and countersigned for statutory audit &amp; Gram Panchayat records.
          </div>
        </div>
      </div>
    </>
  );
};
export default ReportsPage;

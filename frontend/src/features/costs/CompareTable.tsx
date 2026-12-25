import { DataTable } from '../../shared/tables';
import { SEED } from './labels';

/** [항목, 기존 v1, 후보] 표 / Baseline vs candidate rows */
export function CompareTable({ rows }: { rows: string[][] }) {
  return (
    <DataTable className="impact-table" columns={['항목', '기존 v1', `후보 · 시드 ${SEED}`]}>
      {rows.map(([label, v1, candidate]) => (
        <tr key={label}>
          <th>{label}</th>
          <td>{v1}</td>
          <td>{candidate}</td>
        </tr>
      ))}
    </DataTable>
  );
}

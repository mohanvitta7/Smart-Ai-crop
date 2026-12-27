export function VarietySelector({
  varieties,
  grades,
  variety,
  grade,
  onVarietyChange,
  onGradeChange,
}: {
  varieties: string[];
  grades: string[];
  variety: string;
  grade: string;
  onVarietyChange: (v: string) => void;
  onGradeChange: (v: string) => void;
}) {
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <div>
        <label className="label" htmlFor="mp-var">Variety</label>
        <select id="mp-var" className="field" value={variety} onChange={(e) => onVarietyChange(e.target.value)} disabled={varieties.length === 0}>
          <option value="">All Varieties ({varieties.length})</option>
          {varieties.map((v) => <option key={v} value={v}>{v}</option>)}
        </select>
      </div>
      <div>
        <label className="label" htmlFor="mp-grade">Grade</label>
        <select id="mp-grade" className="field" value={grade} onChange={(e) => onGradeChange(e.target.value)} disabled={grades.length === 0}>
          <option value="">All Grades ({grades.length})</option>
          {grades.map((g) => <option key={g} value={g}>{g}</option>)}
        </select>
      </div>
    </div>
  );
}

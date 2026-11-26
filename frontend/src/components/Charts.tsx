import {
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
} from "recharts";
export function DonutChart({
  done,
  running,
  pending,
}: {
  done: number;
  running: number;
  pending: number;
}) {
  const data = [
    { name: "Completed", value: done },
    { name: "In progress", value: running },
    { name: "Pending", value: pending },
  ];
  const total = done + running + pending;
  return (
    <div className="donut">
      <div
        className="donut-graphic"
        role="img"
        aria-label={`${done} completed, ${running} in progress, ${pending} pending. ${total ? Math.round((done / total) * 100) : 0} percent completed.`}
      >
        <ResponsiveContainer width="100%" height={190}>
          <PieChart>
            <Pie
              data={total ? data : [{ name: "No tasks", value: 1 }]}
              dataKey="value"
              innerRadius={68}
              outerRadius={84}
              cornerRadius={5}
              paddingAngle={total ? 4 : 0}
              stroke="none"
              startAngle={90}
              endAngle={-270}
            >
              {(total ? data : [{ name: "Empty", value: 1 }]).map((_, i) => (
                <Cell
                  key={i}
                  fill={
                    total
                      ? ["var(--accent)", "var(--blue)", "var(--track)"][i]
                      : "var(--track)"
                  }
                />
              ))}
            </Pie>
            <Tooltip
              contentStyle={{
                background: "var(--panel)",
                border: "1px solid var(--border)",
                borderRadius: 10,
                color: "var(--text)",
              }}
            />
          </PieChart>
        </ResponsiveContainer>
        <div className="donut-center">
          <strong>
            {total ? Math.round((done / total) * 100) : 0}
            <span>%</span>
          </strong>
          <small>Completed</small>
        </div>
      </div>
      <div className="chart-legend">
        {data.map((item, i) => (
          <div key={item.name}>
            <i
              style={{
                background: ["var(--accent)", "var(--blue)", "var(--track)"][i],
              }}
            />
            <span>{item.name}</span>
            <strong>{item.value}</strong>
          </div>
        ))}
      </div>
    </div>
  );
}
export function ProgressChart({
  data,
}: {
  data: { name: string; progress: number }[];
}) {
  return (
    <>
      <div className="bar-chart">
        <ResponsiveContainer width="100%" height={190}>
          <BarChart data={data}>
            <CartesianGrid
              stroke="var(--border)"
              vertical={false}
              strokeDasharray="3 3"
            />
            <XAxis
              dataKey="name"
              tick={{ fill: "var(--muted)", fontSize: 10 }}
              axisLine={false}
              tickLine={false}
            />
            <YAxis
              domain={[0, 100]}
              tick={{ fill: "var(--muted)", fontSize: 10 }}
              width={30}
              axisLine={false}
              tickLine={false}
            />
            <Tooltip
              cursor={{ fill: "var(--hover)" }}
              contentStyle={{
                background: "var(--panel)",
                border: "1px solid var(--border)",
                borderRadius: 10,
                color: "var(--text)",
              }}
            />
            <Bar
              dataKey="progress"
              name="Average progress (%)"
              fill="var(--accent)"
              radius={[5, 5, 0, 0]}
              maxBarSize={28}
            />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <details className="chart-values">
        <summary>View chart values</summary>
        {data.map((d) => (
          <p key={d.name}>
            {d.name}: {d.progress}%
          </p>
        ))}
      </details>
    </>
  );
}

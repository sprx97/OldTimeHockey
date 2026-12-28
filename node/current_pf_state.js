module.exports = async function currentPFIsStale(pool, year) {
  const [rows] = await pool.execute(
    "SELECT COUNT(*) AS team_count, COALESCE(SUM(currentWeekPF <=> PrevWeekPF), 0) AS matching_count FROM Teams WHERE year = ?",
    [year]
  );
  const teamCount = Number(rows[0].team_count);
  return teamCount > 0 && teamCount === Number(rows[0].matching_count);
};

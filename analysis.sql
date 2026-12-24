-- 每条工单仅保留一条人工判断。预测记录单独存放，不参加本查询。
-- 参数依次为样本分组或“全部”，第二个参数取相同值。
SELECT stage AS stage,
       COUNT(DISTINCT issue_id) AS reports,
       COUNT(DISTINCT CASE WHEN impact = '任务受阻' THEN issue_id END) AS blocked,
       COUNT(DISTINCT CASE WHEN impact = '待核实' OR stage = '待核实'
                           THEN issue_id END) AS unsure
FROM feedback JOIN review USING (issue_id)
WHERE split <> '演示' AND (? = '全部' OR split = ?)
GROUP BY stage
ORDER BY blocked DESC, reports DESC, stage;

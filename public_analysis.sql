-- 1. 产品与状态分布：按仓库和编号唯一计数，Closed 只指关闭。
SELECT product AS 产品, COUNT(*) AS 工单数,
       SUM(issue_state='open') AS Open, SUM(issue_state='closed') AS Closed,
       SUM(language='中文') AS 中文, SUM(language='英文') AS 英文,
       ROUND(AVG(length(summary)),1) AS 平均字数, SUM(comments) AS 评论合计
FROM feedback JOIN github_issue USING(issue_id)
GROUP BY product ORDER BY 工单数 DESC, product;

-- 2. 月度分布：按 UTC 创建月份汇总。采样有配额，不代表投诉趋势。
SELECT substr(opened_date,1,7) AS 月份,
       SUM(product='Dify') AS Dify, SUM(product='RAGFlow') AS RAGFlow,
       SUM(product='FastGPT') AS FastGPT, COUNT(*) AS 合计
FROM feedback JOIN github_issue USING(issue_id)
GROUP BY 月份 ORDER BY 月份;

-- 3. 文本长度：按清洗后的 Unicode 字符数分箱，包含换行及空格。
SELECT CASE WHEN length(summary)<200 THEN '1 · 少于200'
       WHEN length(summary)<600 THEN '2 · 200至599'
       WHEN length(summary)<1500 THEN '3 · 600至1499'
       WHEN length(summary)<=6000 THEN '4 · 1500至6000'
       ELSE '5 · 超过6000' END AS 正文长度, COUNT(*) AS 工单数
FROM feedback JOIN github_issue USING(issue_id) GROUP BY 正文长度 ORDER BY 正文长度;

-- 4. 语言分布：启发式估计的是主要书写语言，不推断用户所在地。
SELECT language AS 主要语言, COUNT(*) AS 工单数
FROM github_issue GROUP BY language ORDER BY 工单数 DESC;

-- 5. 评论分布：评论数不是受影响人数，不抓取评论正文。
SELECT CASE WHEN comments=0 THEN '1 · 无评论' WHEN comments<=2 THEN '2 · 1至2'
       WHEN comments<=5 THEN '3 · 3至5' WHEN comments<=10 THEN '4 · 6至10'
       ELSE '5 · 11及以上' END AS 评论数, COUNT(*) AS 工单数
FROM github_issue GROUP BY 评论数 ORDER BY 评论数;

-- 6. 完全同文：统计重复组全部成员及首条以外的额外条目，不删除独立工单。
SELECT COUNT(*) AS 重复组数, COALESCE(SUM(n),0) AS 涉及工单,
       COALESCE(SUM(n-1),0) AS 额外条目 FROM (
       SELECT summary, COUNT(*) AS n FROM feedback JOIN github_issue USING(issue_id)
       GROUP BY summary HAVING COUNT(*)>1);

-- 7. 人工候选：独立清单不改变原业务分组，不读取预测或人工答案。
SELECT product AS 产品, cohort AS 候选组, COUNT(*) AS 数量, SUM(language='中文') AS 中文,
       SUM(language='英文') AS 英文
FROM sample_candidate c JOIN github_issue g USING(issue_id) JOIN feedback USING(issue_id)
WHERE c.version=g.dataset GROUP BY product,cohort ORDER BY product,cohort;

-- 8. 高频词的输入：标题与反馈内容交给 Python 分词，剔除模板及常见停用词。
SELECT title,summary FROM feedback JOIN github_issue USING(issue_id) ORDER BY issue_id;

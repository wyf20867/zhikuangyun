<template>
  <div class="agent-search-page">
    <div class="page-head">
      <div>
        <div class="page-head-label">RAG Evaluation</div>
        <div class="page-head-title">问答评估</div>
        <div class="page-head-sub">
          用固定问题检查回答与引用，记录人工评价，对比每次调整的效果。检索测试已合并进下方「评估用例」每行的展开区。
        </div>
      </div>
      <div class="head-actions">
        <el-badge :value="history.length" :hidden="!history.length" type="info">
          <el-button @click="histDrawer = true">
            <el-icon style="margin-right: 4px"><Clock /></el-icon>历史记录
          </el-button>
        </el-badge>
      </div>
    </div>

    <div class="search-layout single">
      <!-- 左列：检索参数（自由检索：R-04 可独立调用、参数可调） -->
      <div class="col-left">
        <el-card shadow="never" class="param-card">
          <template #header>
            <div class="card-head collapsible" @click="freeOpen = !freeOpen">
              <span><el-icon><Operation /></el-icon> 检索测试（自由检索 · R-04 可独立调用、参数可调）</span>
              <el-icon class="fold-arrow" :class="{ open: freeOpen }"><ArrowDown /></el-icon>
            </div>
          </template>
          <div v-show="freeOpen">
          <el-form label-position="top">
            <el-form-item label="检索问题">
              <el-input
                v-model="form.question"
                type="textarea"
                :rows="4"
                maxlength="500"
                show-word-limit
                placeholder="例如：巷道掘进时的顶板支护有什么要求？"
                @keydown.enter.exact.prevent="runSearch"
              />
            </el-form-item>
            <el-form-item label="召回数量 K">
              <el-slider v-model="form.top_k" :min="1" :max="10" show-stops show-input />
            </el-form-item>
            <el-form-item label="检索模式">
              <el-radio-group v-model="form.mode">
                <el-radio-button value="hybrid">融合</el-radio-button>
                <el-radio-button value="vector">语义</el-radio-button>
                <el-radio-button value="keyword">关键词</el-radio-button>
              </el-radio-group>
              <div class="mode-tip muted">{{ modeTip }}</div>
            </el-form-item>
            <el-button
              type="primary"
              size="large"
              :loading="loading"
              :disabled="!form.question.trim()"
              @click="runSearch"
            >
              <el-icon v-if="!loading" style="margin-right: 4px"><Search /></el-icon>
              执行检索
            </el-button>
          </el-form>
          </div>
        </el-card>
      </div>

      <!-- 右：召回结果（固定高度，内容多时内部滚动） -->
      <el-card v-show="freeOpen" shadow="never" class="result-card" :class="{ 'is-empty': !results.length && !loading }">
        <template #header>
          <span class="card-head">
            <el-icon><List /></el-icon> 召回结果
            <el-tag v-if="results.length" size="small" effect="plain" style="margin-left: 8px">
              {{ results.length }} 条
            </el-tag>
          </span>
        </template>
        <el-empty
          v-if="!results.length && !loading"
          :image-size="80"
          :description="
            searched
              ? '未召回到候选片段，试试换一种检索模式或调整 K'
              : '输入问题并执行检索，结果将展示在这里'
          "
        />
        <div v-for="(c, i) in results" :key="i" class="hit-item">
          <div class="hit-head">
            <el-tag size="small" type="primary" effect="plain">Top {{ i + 1 }}</el-tag>
            <span class="hit-title">{{ c.spec }}{{ c.article_no }}</span>
          </div>
          <div class="hit-scores">
            <el-tag v-if="c.score != null" size="small" effect="plain">融合 {{ c.score }}</el-tag>
            <el-tag
              v-if="c.vector_score != null"
              size="small"
              effect="plain"
              type="success"
            >
              语义 {{ c.vector_score }}
            </el-tag>
            <el-tag
              v-if="c.keyword_score != null"
              size="small"
              effect="plain"
              type="warning"
            >
              关键词 {{ c.keyword_score }}
            </el-tag>
          </div>
          <div class="hit-content">{{ c.content }}</div>
        </div>
      </el-card>
    </div>

    <!-- RAG 评估（验收项 R-09）：评估用例 / 运行记录 双 Tab -->
    <el-card shadow="never" class="eval-card">
      <template #header>
        <div class="card-head eval-head">
          <span class="card-head">
            <el-icon><TrendCharts /></el-icon> RAG 评估
          </span>
          <div class="eval-ctrl">
            <el-button
              v-if="evalResult"
              size="small"
              :icon="Download"
              title="把本次评估结果导出为 Markdown 报告"
              @click="downloadReport"
            >
              导出报告
            </el-button>
          </div>
        </div>
      </template>

      <div class="eval-desc muted">
        固定问题集逐题判定：检索是否命中预期依据、回答是否有引用支撑、资料外是否诚实拒答，
        并对比 hybrid / vector / keyword 三种检索模式。全部本地执行，不调用大模型、不写问答历史。
      </div>

      <div class="eval-warn">
        机器规则全绿仅代表<em>格式与引用合规</em>，不代表答案正确；请结合「有依据」「资料外」与人工复核综合判断。
      </div>

      <el-tabs v-model="evalTab" class="eval-tabs">
        <!-- 评估用例：可勾选 / 增删改 / 启停 / 单条或批量运行 -->
        <el-tab-pane label="评估用例" name="cases">
          <div class="case-toolbar">
            <el-button type="primary" size="small" @click="openCaseDialog()">
              <el-icon style="margin-right: 4px"><Plus /></el-icon>新增用例
            </el-button>
            <el-button size="small" @click="importSeed">导入示例</el-button>
            <span class="muted case-count">已启用 {{ evalEnabledCount }}/{{ evalCases.length }} 条</span>
            <span class="case-toolbar-right">
              <el-input v-model="evalRunName" size="small" placeholder="运行名称（可选）" class="run-name" />
              <span class="muted">K</span>
              <el-input-number v-model="evalTopK" :min="1" :max="20" size="small" controls-position="right" class="eval-k" />
              <el-checkbox v-model="evalWithAnswer" size="small">含离线问答</el-checkbox>
              <el-button size="small" :disabled="!evalSelCases.length" @click="runEval('sel')">
                运行选中 ({{ evalSelCases.length }})
              </el-button>
              <el-button type="primary" size="small" :loading="evalLoading" @click="runEval('all')">
                <el-icon v-if="!evalLoading" style="margin-right: 4px"><CaretRight /></el-icon>
                运行全部启用用例
              </el-button>
            </span>
          </div>

          <el-table
            ref="caseTableRef"
            :data="pagedCases"
            size="small"
            border
            class="case-table"
            :row-class-name="({ row }) => (row.enabled ? '' : 'case-row-disabled')"
            @selection-change="(rows) => (evalSelCases = rows)"
            @expand-change="onCaseExpand"
          >
            <el-table-column type="expand">
              <template #default="{ row }">
                <div class="case-expand">
                  <!-- 左：检索候选（合并进来的「检索测试」） -->
                  <div class="expand-col">
                    <div class="expand-head">
                      <span><el-icon><List /></el-icon> 检索候选（{{ evalMode }} · K={{ evalTopK }}）</span>
                      <el-button link size="small" :loading="caseHitsLoading[row.id]" @click="fetchCaseHits(row)">
                        刷新召回
                      </el-button>
                    </div>
                    <div v-if="caseHitsLoading[row.id]" class="muted">检索中…</div>
                    <el-empty v-else-if="!caseHits[row.id]?.length" :image-size="50" description="未召回到候选片段，可调整 K / 模式后刷新召回" />
                    <div v-else>
                      <div v-for="(c, i) in caseHits[row.id]" :key="i" class="hit-item">
                        <div class="hit-head">
                          <el-tag size="small" type="primary" effect="plain">Top {{ i + 1 }}</el-tag>
                          <span class="hit-title">{{ c.spec }}{{ c.article_no }}</span>
                        </div>
                        <div class="hit-scores">
                          <el-tag v-if="c.score != null" size="small" effect="plain">融合 {{ c.score }}</el-tag>
                          <el-tag v-if="c.vector_score != null" size="small" effect="plain" type="success">语义 {{ c.vector_score }}</el-tag>
                          <el-tag v-if="c.keyword_score != null" size="small" effect="plain" type="warning">关键词 {{ c.keyword_score }}</el-tag>
                        </div>
                        <div class="hit-content">{{ c.content }}</div>
                      </div>
                    </div>
                  </div>
                  <!-- 右：评估结论（与检索候选并排） -->
                  <div class="expand-col">
                    <div class="expand-head"><el-icon><TrendCharts /></el-icon> 评估结论</div>
                    <div v-if="evalRowOf(row.id)">
                      <div class="verdict-row">检索命中：<span :class="evalRowOf(row.id).hit ? 'ok' : 'bad'">{{ evalRowOf(row.id).hit ? '✅' : '❌' }}</span></div>
                      <div class="verdict-row">有依据：<span :class="evalRowOf(row.id).grounded ? 'ok' : 'bad'">{{ evalRowOf(row.id).grounded ? '✅' : '❌' }}</span></div>
                      <div class="verdict-row">
                        机器规则：通过 {{ ruleStat(evalRowOf(row.id)).pass }}/{{ ruleStat(evalRowOf(row.id)).total }}
                        <span v-if="ruleStat(evalRowOf(row.id)).fails.length" class="rule-fails muted">未过 R{{ ruleStat(evalRowOf(row.id)).fails.join('、R') }}</span>
                      </div>
                      <div v-if="evalRowOf(row.id).out_of_scope" class="verdict-row">
                        资料外处理：<span :class="evalRowOf(row.id).oos_ok ? 'ok' : 'bad'">{{ evalRowOf(row.id).oos_ok ? '诚实拒答 ✅' : '伪造引用 ❌' }}</span>
                      </div>
                      <div v-if="evalRowOf(row.id).answer" class="verdict-answer">
                        <div class="muted">生成答案：</div>
                        <div class="verdict-answer-text">{{ evalRowOf(row.id).answer }}</div>
                      </div>
                    </div>
                    <div v-else class="muted">
                      先在上方「运行全部启用用例」生成评估结论，展开行将显示命中 / 有依据 / 机器规则 / 资料外处理等结果。
                    </div>
                  </div>
                </div>
              </template>
            </el-table-column>
            <el-table-column type="selection" width="40" :selectable="(row) => row.enabled" />
            <el-table-column label="#" width="50" align="center">
              <template #default="{ $index }">{{ (evalCasePage - 1) * 10 + $index + 1 }}</template>
            </el-table-column>
            <el-table-column label="用例 / 问题" min-width="230">
              <template #default="{ row }">
                <div class="case-q">{{ row.question }}</div>
                <div v-if="row.expected_basis" class="case-exp muted">{{ row.expected_basis }}</div>
              </template>
            </el-table-column>
            <el-table-column label="预期检索" width="96" align="center">
              <template #default="{ row }">
                <el-tag size="small" effect="plain" :type="typeTag(row.type)">{{ typeName(row.type) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="最低来源要求" width="120" align="center">
              <template #default="{ row }">
                <span v-if="row.type === 'out_of_scope'" class="muted">—</span>
                <span v-else>≥ {{ row.min_sources }} 条依据</span>
              </template>
            </el-table-column>
            <el-table-column label="状态" width="70" align="center">
              <template #default="{ row }">
                <el-switch :model-value="row.enabled" @change="(v) => toggleCase(row, v)" />
              </template>
            </el-table-column>
            <el-table-column label="操作" width="184" align="center">
              <template #default="{ row }">
                <el-button size="small" text type="primary" @click="runEval([row.id])">运行</el-button>
                <el-button size="small" text @click="openCaseDialog(row)">编辑</el-button>
                <el-button size="small" text type="danger" @click="deleteCase(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
          <div class="case-pager">
            <span class="muted">共 {{ evalCases.length }} 条</span>
            <el-pagination
              layout="prev, pager, next"
              :total="evalCases.length"
              :page-size="10"
              size="small"
              @current-change="(p) => (evalCasePage = p)"
            />
          </div>
        </el-tab-pane>

        <!-- 运行记录：历史列表 + 双轨人工评价 + 两次运行对比视图 -->
        <el-tab-pane label="运行记录" name="runs">
          <div class="hist-toolbar">
            <span class="muted">共 {{ evalRuns.length }} 次运行 · 勾选 2 次可对比（1.7.5）</span>
            <el-button size="small" @click="loadRuns">刷新</el-button>
          </div>
          <el-table :data="evalRuns" size="small" border max-height="300" class="eval-runs-table">
            <el-table-column width="44" align="center">
              <template #default="{ row }">
                <el-checkbox
                  :model-value="evalCompareSel.includes(row.id)"
                  :disabled="!evalCompareSel.includes(row.id) && evalCompareSel.length >= 2"
                  @change="(v) => toggleCompare(row.id, v)"
                />
              </template>
            </el-table-column>
            <el-table-column prop="id" label="ID" width="54" />
            <el-table-column label="名称" min-width="120">
              <template #default="{ row }">{{ row.run_name || '—' }}</template>
            </el-table-column>
            <el-table-column label="时间" width="150">
              <template #default="{ row }">{{ fmtTime(row.created_at) }}</template>
            </el-table-column>
            <el-table-column prop="mode" label="模式" width="78" />
            <el-table-column label="命中率" width="74" align="center">
              <template #default="{ row }">{{ row.hit_rate != null ? pct(row.hit_rate) : '—' }}</template>
            </el-table-column>
            <el-table-column label="有依据" width="74" align="center">
              <template #default="{ row }">{{ row.grounded_rate != null ? pct(row.grounded_rate) : '—' }}</template>
            </el-table-column>
            <el-table-column label="规则通过" width="84" align="center">
              <template #default="{ row }">{{ row.machine_pass_rate != null ? pct(row.machine_pass_rate) : '—' }}</template>
            </el-table-column>
            <el-table-column label="人工" width="84" align="center">
              <template #default="{ row }">
                <el-tag v-if="row.human_verdict === 'approved'" size="small" type="success" effect="plain">认可</el-tag>
                <el-tag v-else-if="row.human_verdict === 'needs_improvement'" size="small" type="danger" effect="plain">需改进</el-tag>
                <span v-else class="muted">未评</span>
              </template>
            </el-table-column>
            <el-table-column label="操作" min-width="156">
              <template #default="{ row }">
                <el-button size="small" text type="success" @click="setVerdict(row.id, 'approved')">认可</el-button>
                <el-button size="small" text type="danger" @click="setVerdict(row.id, 'needs_improvement')">需改进</el-button>
                <el-button size="small" text @click="rerun(row.id)">重跑</el-button>
              </template>
            </el-table-column>
          </el-table>

          <div v-if="evalCompare" class="compare-panel">
            <h4 class="cmp-title">对比视图（1.7.5）</h4>
            <div class="cmp-summary">
              <div class="cmp-col">
                <div class="cmp-h">A · #{{ evalCompare.a.id }} · {{ fmtTime(evalCompare.a.created_at) }}</div>
                <div class="muted">模式 {{ evalCompare.a.mode }} · K={{ evalCompare.a.top_k }}</div>
                <div>命中 {{ pct(evalCompare.a.summary.hit_rate) }} · 有依据 {{ pct(evalCompare.a.summary.grounded_rate) }}</div>
                <div>规则通过 {{ evalCompare.a.summary.machine_pass_rate != null ? pct(evalCompare.a.summary.machine_pass_rate) : '—' }}</div>
                <div>耗时 {{ fmtSec(evalCompare.a.elapsed_ms) }}</div>
              </div>
              <div class="cmp-col">
                <div class="cmp-h">B · #{{ evalCompare.b.id }} · {{ fmtTime(evalCompare.b.created_at) }}</div>
                <div class="muted">模式 {{ evalCompare.b.mode }} · K={{ evalCompare.b.top_k }}</div>
                <div>命中 {{ pct(evalCompare.b.summary.hit_rate) }} · 有依据 {{ pct(evalCompare.b.summary.grounded_rate) }}</div>
                <div>规则通过 {{ evalCompare.b.summary.machine_pass_rate != null ? pct(evalCompare.b.summary.machine_pass_rate) : '—' }}</div>
                <div>
                  耗时 {{ fmtSec(evalCompare.b.elapsed_ms) }}
                  <el-tooltip
                    v-if="evalCompare.elapsed_degrade > 0.3"
                    placement="top"
                    :content="`性能劣化 = (B耗时 ${fmtSec(evalCompare.b.elapsed_ms)} − A耗时 ${fmtSec(evalCompare.a.elapsed_ms)}) / A耗时 ${fmtSec(evalCompare.a.elapsed_ms)} ≈ ${pct(evalCompare.elapsed_degrade)}；B 约为 A 的 ${(evalCompare.b.elapsed_ms / Math.max(1, evalCompare.a.elapsed_ms)).toFixed(1)} 倍。差异通常来自检索模式（hybrid 双路 vs vector 单路）、K 值或是否含离线问答`"
                  >
                    <span class="bad"> ⚠ 劣化 {{ pct(evalCompare.elapsed_degrade) }}</span>
                  </el-tooltip>
                </div>
              </div>
            </div>
            <div v-if="evalCompare.flips.length" class="cmp-flips">
              <span class="muted">状态翻转（规则通过题数 A→B）：</span>
              <el-tooltip
                v-for="f in evalCompare.flips"
                :key="f.rid"
                placement="top"
                :content="`R${f.rid} ${evalRuleMeta[f.rid]?.label || ''}：A 通过 ${f.pa} 题 → B 通过 ${f.pb} 题，${f.pb > f.pa ? '变好' : '变差'}`"
              >
                <span class="rule-chip" :class="f.kind">R{{ f.rid }}: {{ f.pa }}→{{ f.pb }}</span>
              </el-tooltip>
            </div>
            <el-table :data="evalCompare.rows" size="small" border max-height="320" class="cmp-table">
              <el-table-column prop="id" label="#" width="44" />
              <el-table-column prop="question" label="问题" min-width="150" show-overflow-tooltip />
              <el-table-column label="A 答案" min-width="190" show-overflow-tooltip>
                <template #default="{ row }">{{ row.aAnswer }}</template>
              </el-table-column>
              <el-table-column label="B 答案" min-width="190" show-overflow-tooltip>
                <template #default="{ row }">{{ row.bAnswer }}</template>
              </el-table-column>
              <el-table-column label="差异" width="68" align="center">
                <template #default="{ row }">
                  <span :class="row.diff ? 'bad' : 'muted'">{{ row.diff ? '不同' : '一致' }}</span>
                </template>
              </el-table-column>
            </el-table>
          </div>
        </el-tab-pane>
      </el-tabs>

      <!-- 逐题跑分进度条：每题一个请求，实时推进，可中途停止 -->
      <div v-if="evalLoading" class="eval-progress">
        <div class="eval-progress-head">
          <span class="eval-progress-title">
            评估进行中：<b>{{ evalProgress.done }}/{{ evalProgress.total }}</b>
            <span v-if="evalProgress.current" class="muted eval-progress-q">
              当前：{{ evalProgress.current }}
            </span>
          </span>
          <span class="eval-progress-right">
            <span class="muted">已耗时 {{ (evalProgress.elapsed / 1000).toFixed(1) }}s</span>
            <el-button size="small" text type="danger" @click="stopEval">停止评估</el-button>
          </span>
        </div>
        <el-progress
          :percentage="evalProgress.total ? Math.round((evalProgress.done / evalProgress.total) * 100) : 0"
          :stroke-width="10"
          :show-text="false"
        />
      </div>

      <el-empty
        v-if="!evalResult && !evalLoading"
        description="在「评估用例」中点击「运行全部启用用例」开始评估"
        :image-size="60"
      />

      <template v-if="evalResult">
        <div class="eval-stats">
          <div class="stat">
            <div class="stat-num">{{ pct(evalResult.summary.hit_rate) }}</div>
            <div class="stat-label">检索命中率</div>
            <div class="stat-sub muted">
              {{ evalResult.summary.hit }}/{{ evalResult.summary.answerable }}
            </div>
          </div>
          <div class="stat">
            <div class="stat-num">{{ pct(evalResult.summary.grounded_rate) }}</div>
            <div class="stat-label">有依据回答</div>
            <div class="stat-sub muted">
              {{ evalResult.summary.grounded }}/{{ evalResult.summary.answerable }}
            </div>
          </div>
          <div class="stat">
            <div class="stat-num">
              {{ evalResult.summary.oos_ok }}/{{ evalResult.summary.out_of_scope }}
            </div>
            <div class="stat-label">资料外诚实处理</div>
            <div class="stat-sub muted">明确说明不足、未伪造引用</div>
          </div>
          <div class="stat">
            <div class="stat-num">
              {{ evalResult.elapsed_ms }}<span class="unit">ms</span>
            </div>
            <div class="stat-label">总耗时</div>
            <div class="stat-sub muted">K={{ evalResult.dataset.top_k }}</div>
          </div>
        </div>

        <!-- 机器规则 + 检索模式对比：合并一行紧凑展示（灰色=不适用） -->
        <div class="compare-row">
          <template v-if="evalResult.summary.rules_summary">
            <el-tooltip
              :content="evalResult.summary.machine_pass_rate != null ? '整体通过率 ' + pct(evalResult.summary.machine_pass_rate) : '11 条质量门禁'"
              placement="top"
            >
              <span class="compare-title">机器规则</span>
            </el-tooltip>
            <el-tooltip
              v-for="rid in Object.keys(evalResult.summary.rules_summary)"
              :key="rid"
              :content="ruleLabel(rid)"
              placement="top"
            >
              <span
                class="rule-chip"
                :class="ruleChipClass(evalResult.summary.rules_summary[rid])"
                :title="ruleLabel(rid)"
              >
                R{{ rid }} {{ evalResult.summary.rules_summary[rid].pass }}/{{ evalResult.summary.rules_summary[rid].pass + evalResult.summary.rules_summary[rid].fail }}
              </span>
            </el-tooltip>
            <span class="rule-legend-toggle" @click="evalRuleOpen = !evalRuleOpen">
              {{ evalRuleOpen ? '收起说明' : '规则说明' }}
            </span>
            <span class="meta-divider"></span>
          </template>
          <span class="compare-title">检索模式对比</span>
          <el-tooltip
            v-for="(n, m) in evalResult.compare.modes"
            :key="m"
            :content="`点击切换到 ${m} 模式并重新跑分，查看该模式下哪些题召回失败`"
            placement="top"
          >
            <el-tag
              size="small"
              :effect="evalMode === m ? 'light' : 'plain'"
              :type="evalMode === m ? 'primary' : 'info'"
              class="mode-tag"
              @click="switchMode(m)"
            >
              {{ m }} {{ n }}/{{ evalResult.compare.total }}
            </el-tag>
          </el-tooltip>
          <span class="muted idx-status">
            索引：条文 {{ evalResult.vector_status?.indexed }}/{{ evalResult.vector_status?.total }}
            <template v-if="evalResult.vector_status?.chunk_total">
              · 片段 {{ evalResult.vector_status?.chunk_indexed }}/{{
                evalResult.vector_status?.chunk_total
              }}
            </template>
          </span>
        </div>

        <!-- 11 条机器规则说明（点「规则说明」展开，无需悬停） -->
        <div v-if="evalRuleOpen && evalResult.summary.rules_summary" class="rule-legend">
          <div
            v-for="rid in Object.keys(evalResult.summary.rules_summary)"
            :key="rid"
            class="rule-legend-item"
          >
            <span class="rule-chip" :class="ruleChipClass(evalResult.summary.rules_summary[rid])">
              R{{ rid }}
            </span>
            <span class="rule-legend-label">
              {{ evalRuleMeta[rid]?.label || '—' }}
              <em v-if="evalRuleMeta[rid]?.default">（默认）</em>
            </span>
            <span class="muted">
              通过 {{ evalResult.summary.rules_summary[rid].pass }} ·
              失败 {{ evalResult.summary.rules_summary[rid].fail }} ·
              不适用 {{ evalResult.summary.rules_summary[rid].na }}
            </span>
          </div>
        </div>

        <el-table :data="evalResult.rows" size="small" border max-height="380" class="eval-table">
          <el-table-column prop="id" label="#" width="46" />
          <el-table-column label="类型" width="100">
            <template #default="{ row }">
              <el-tag size="small" effect="plain" :type="typeTag(row.type)">
                {{ typeName(row.type) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="question" label="问题" min-width="200" show-overflow-tooltip />
          <el-table-column :label="`检索命中（${evalMode}）`" width="130" align="center">
            <template #default="{ row }">
              <span v-if="row.out_of_scope" class="muted">—</span>
              <span v-else :class="row.hit ? 'ok' : 'bad'">{{ row.hit ? '✅' : '❌' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="有依据（混合问答）" width="140" align="center">
            <template #default="{ row }">
              <span v-if="row.grounded === null || row.out_of_scope" class="muted">—</span>
              <span v-else :class="row.grounded ? 'ok' : 'bad'">{{ row.grounded ? '✅' : '❌' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="机器规则" width="120" align="center">
            <template #default="{ row }">
              <span :class="ruleStat(row).fails.length ? 'bad' : 'ok'">{{ ruleStat(row).pass }}/{{ ruleStat(row).total }}</span>
              <div v-if="ruleStat(row).fails.length" class="rule-fails muted">
                未过 R{{ ruleStat(row).fails.join('、R') }}
              </div>
            </template>
          </el-table-column>
          <el-table-column label="资料外处理" width="96" align="center">
            <template #default="{ row }">
              <span v-if="row.oos_ok === null" class="muted">—</span>
              <span v-else :class="row.oos_ok ? 'ok' : 'bad'">
                {{ row.oos_ok ? '✅ 诚实' : '❌ 伪造' }}
              </span>
            </template>
          </el-table-column>
          <el-table-column label="置信" width="76">
            <template #default="{ row }">
              <span class="muted">{{ row.confidence || '—' }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="top1" label="Top1 候选（分数）" min-width="200" show-overflow-tooltip />
          <el-table-column prop="expected" label="预期依据" min-width="200" show-overflow-tooltip />
        </el-table>
      </template>
    </el-card>

    <!-- 历史检索记录抽屉：平时收起，不占页面空间 -->
    <el-drawer v-model="histDrawer" title="历史检索记录" size="360px" class="hist-drawer">
      <div v-if="history.length" class="hist-toolbar">
        <span class="muted">共 {{ history.length }} 条 · 点击回填并重新检索</span>
        <el-button size="small" text type="danger" @click="clearHistory">清空</el-button>
      </div>
      <el-empty v-if="!history.length" description="暂无检索记录" :image-size="60" />
      <div v-else class="hist-list">
        <div v-for="h in history" :key="h.id" class="hist-item" @click="applyHistory(h)">
          <div class="hist-q" :title="h.question">{{ h.question }}</div>
          <div class="hist-meta">
            <el-tag size="small" effect="plain">{{ modeName(h.mode) }}</el-tag>
            <span class="muted">K={{ h.top_k }} · 命中 {{ h.hits }} 条 · {{ h.time }}</span>
            <el-icon class="hist-del" title="删除该条" @click.stop="removeHistory(h)">
              <Close />
            </el-icon>
          </div>
        </div>
      </div>
    </el-drawer>

    <!-- 新增 / 编辑评估用例 -->
    <el-dialog v-model="caseDialogVisible" :title="caseEditId ? '编辑用例' : '新增用例'" width="560px" class="case-dialog">
      <el-form :model="caseForm" label-width="88px" label-position="right">
        <el-form-item label="评估问题" required>
          <el-input v-model="caseForm.question" type="textarea" :rows="2" placeholder="输入评估问题" />
        </el-form-item>
        <el-form-item label="预期检索">
          <el-radio-group v-model="caseForm.type">
            <el-radio value="direct">直接</el-radio>
            <el-radio value="paraphrase">同义改写</el-radio>
            <el-radio value="out_of_scope">资料外</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="预期依据">
          <div style="display: flex; gap: 8px; width: 100%; align-items: center">
            <el-input v-model="caseForm.expect_spec" placeholder="规程名，如：煤矿安全规程" style="flex: 1 1 0; min-width: 0" :disabled="caseForm.type === 'out_of_scope'" />
            <el-input v-model="caseForm.expect_article_no" placeholder="条号，如：第一百八十条" style="flex: 0 0 42%" :disabled="caseForm.type === 'out_of_scope'" />
          </div>
          <div v-if="caseForm.type === 'out_of_scope'" class="muted" style="width: 100%; font-size: 11.5px; margin-top: 4px">
            资料外用例无需填写预期依据，评估只判定是否诚实拒答
          </div>
        </el-form-item>
        <el-form-item label="来源要求">
          <div style="display: flex; gap: 8px; width: 100%; align-items: center">
            <el-input-number v-model="caseForm.min_sources" :min="1" :max="20" size="small" controls-position="right" style="width: 110px" />
            <span class="muted">条依据（命中数 ≥ 此值才算通过）</span>
          </div>
        </el-form-item>
        <el-form-item label="依据说明">
          <el-input v-model="caseForm.expected_basis" placeholder="展示用，如：应引用爆破警戒距离相关规定" />
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="caseForm.enabled" />
          <span class="muted" style="margin-left: 10px">停用后不参与「运行全部启用用例」</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="caseDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="saveCase">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Clock, Plus } from '@element-plus/icons-vue'
import {
  agentSearch, agentEvalSet, agentEvalStep, agentEvalRun,
  agentEvalRuns, agentEvalRunDetail, agentEvalRerun, agentEvalReview,
  agentEvalCases, agentEvalCaseCreate, agentEvalCaseUpdate,
  agentEvalCaseDelete, agentEvalCaseImport,
} from '@/api'

const form = ref({ question: '', top_k: 5, mode: 'hybrid' })
const results = ref([])
const loading = ref(false)
const searched = ref(false)
const histDrawer = ref(false) // 历史记录抽屉
const freeOpen = ref(false) // 自由检索（R-04）面板折叠状态，进入页面默认收起

// 用例行展开后的检索候选缓存：{ caseId: candidates[] } / { caseId: loadingBool }
const caseHits = ref({})
const caseHitsLoading = ref({})

// ===== RAG 固定评估问题集一键跑分（逐题执行 + 实时进度）=====
const evalLoading = ref(false)
const evalResult = ref(null)
const evalTopK = ref(5)
const evalWithAnswer = ref(true)
const evalMode = ref('hybrid') // 逐题「检索命中」的判定模式，点对比标签可切换
const evalProgress = ref({ done: 0, total: 0, current: '', elapsed: 0 })
const evalStop = ref(false) // 停止标志：当前题跑完即中止
const evalRuleMeta = ref({}) // 机器规则元信息（标签 / 是否默认实现）
const evalRuleOpen = ref(true) // 是否展开 11 条规则说明清单（默认展开，无需悬停即可查看规则名）

// 1.7.3/1.7.5 运行历史 / 对比视图状态
const evalHistDrawer = ref(false)
const evalRuns = ref([])
const evalCompareSel = ref([])
const evalCompare = ref(null)

// 双 Tab：评估用例 / 运行记录
const evalTab = ref('cases')
// 评估用例（数据库为准）
const evalCases = ref([])
const evalSelCases = ref([]) // 用例表格中勾选的行
const evalRunName = ref('') // 运行名称（可选）
const evalCasePage = ref(1)
const caseTableRef = ref(null)
const caseDialogVisible = ref(false)
const caseEditId = ref(null)
const caseForm = ref({
  question: '', type: 'direct',
  expect_spec: '', expect_article_no: '', expected_basis: '',
  min_sources: 1, enabled: true,
})

const evalEnabledCount = computed(() => evalCases.value.filter((c) => c.enabled).length)
const pagedCases = computed(() => {
  const start = (evalCasePage.value - 1) * 10
  return evalCases.value.slice(start, start + 10)
})

const TYPE_NAMES = { direct: '直接', paraphrase: '同义改写', out_of_scope: '资料外' }
const typeName = (t) => TYPE_NAMES[t] || t
const typeTag = (t) => ({ direct: 'primary', paraphrase: 'warning', out_of_scope: 'info' })[t] || 'info'
const pct = (v) => `${Math.round((v || 0) * 100)}%`

// 按已完成题目重算汇总与三模式对比（口径与后端 /eval/run 一致）
function recomputeEval() {
  const r = evalResult.value
  if (!r) return
  const rows = r.rows
  const ans = rows.filter((x) => !x.out_of_scope)
  const oos = rows.filter((x) => x.out_of_scope)
  const hit = ans.filter((x) => x.hit).length
  const grounded = ans.filter((x) => x.grounded).length
  r.summary = {
    answerable: ans.length,
    out_of_scope: oos.length,
    hit,
    hit_rate: ans.length ? hit / ans.length : 0,
    grounded,
    grounded_rate: ans.length ? grounded / ans.length : 0,
    oos_ok: oos.filter((x) => x.oos_ok).length,
  }
  r.compare.total = ans.length
  r.compare.modes = {
    hybrid: ans.filter((x) => x.mode_hits?.hybrid).length,
    vector: ans.filter((x) => x.mode_hits?.vector).length,
    keyword: ans.filter((x) => x.mode_hits?.keyword).length,
  }
}

async function runEval(scope = 'all') {
  if (evalLoading.value) return
  let cases
  if (Array.isArray(scope)) cases = evalCases.value.filter((c) => scope.includes(c.id))
  else if (scope === 'sel') {
    cases = evalSelCases.value
    if (!cases.length) return ElMessage.warning('请先勾选要运行的用例')
  } else {
    cases = evalCases.value.filter((c) => c.enabled)
    if (!cases.length) return ElMessage.warning('没有已启用的用例')
  }

  evalLoading.value = true
  evalStop.value = false
  const startedAt = Date.now()
  const timer = setInterval(() => {
    evalProgress.value.elapsed = Date.now() - startedAt
  }, 100)
  try {
    // 规则元信息（标签 / 是否默认）—— 仅首次拉取
    if (!Object.keys(evalRuleMeta.value).length) await loadRuleMeta()
    evalProgress.value = { done: 0, total: cases.length, current: '', elapsed: 0 }
    evalResult.value = {
      dataset: {
        name: '施工安全规范知识库',
        version: 'v1',
        top_k: evalTopK.value,
        mode: evalMode.value,
        total: cases.length,
      },
      vector_status: null,
      rows: [],
      summary: {
        answerable: 0, out_of_scope: 0, hit: 0,
        hit_rate: 0, grounded: 0, grounded_rate: 0, oos_ok: 0,
      },
      compare: {
        total: 0,
        modes: { hybrid: 0, vector: 0, keyword: 0 },
        desc: { hybrid: '', vector: '', keyword: '' },
      },
      elapsed_ms: 0,
    }
    // 逐题评估：每题一个请求，完成一题推进一格进度
    for (const c of cases) {
      if (evalStop.value) break
      evalProgress.value.current = c.question
      const res = await agentEvalStep({
        question_id: c.id,
        top_k: evalTopK.value,
        with_answer: evalWithAnswer.value,
        mode: evalMode.value,
      })
      if (!evalResult.value.vector_status && res.data.vector_status) {
        evalResult.value.vector_status = res.data.vector_status
      }
      evalResult.value.rows.push(res.data.row)
      recomputeEval()
      evalProgress.value.done++
    }
    // 完整跑分并落库（冻结快照 + 生成 rules_summary/run_id），用权威结果替换渐进骨架
    if (!evalStop.value) {
      try {
        const finalRes = await agentEvalRun({
          top_k: evalTopK.value,
          with_answer: evalWithAnswer.value,
          mode: evalMode.value,
          case_ids: cases.map((c) => c.id),
          run_name: evalRunName.value || null,
        })
        evalResult.value = finalRes.data
      } catch (e) {
        // 落库失败则保留渐进结果
      }
    }
    evalResult.value.elapsed_ms = Date.now() - startedAt
    if (evalStop.value) {
      ElMessage.warning(`评估已停止：已完成 ${evalResult.value.rows.length}/${cases.length} 题，统计仅含已完成部分`)
    } else {
      ElMessage.success(`评估完成，共 ${cases.length} 题，耗时 ${evalResult.value.elapsed_ms} ms`)
    }
  } catch (err) {
    ElMessage.error(err?.response?.data?.detail || '评估失败')
  } finally {
    clearInterval(timer)
    evalLoading.value = false
  }
}

// 停止评估：当前这一题跑完后就地中止，保留已完成结果
function stopEval() {
  evalStop.value = true
}

// 用例行展开：左栏「检索候选」实时召回（合并进来的检索测试）
async function fetchCaseHits(row) {
  caseHitsLoading.value[row.id] = true
  try {
    const res = await agentSearch({
      question: row.question,
      top_k: evalTopK.value,
      mode: evalMode.value,
      source: 'all',
    })
    caseHits.value[row.id] = res.data?.candidates || []
  } catch (e) {
    caseHits.value[row.id] = []
  } finally {
    caseHitsLoading.value[row.id] = false
  }
}
// 展开用例行时自动拉取一次检索候选
function onCaseExpand(row, expandedRows) {
  if (expandedRows.some((r) => r.id === row.id)) fetchCaseHits(row)
}
// 取该用例在最近一次评估结果中的逐题结论（无则提示先运行评估）
function evalRowOf(id) {
  return evalResult.value?.rows?.find((r) => r.id === id) || null
}

// 单题机器规则通过计数（排除 n/a）
function ruleStat(row) {
  const r = (row && row.rules) || {}
  let pass = 0
  let total = 0
  const fails = []
  for (const rid of Object.keys(r)) {
    const v = r[rid]
    if (v === null || v === undefined) continue
    total++
    if (v) pass++
    else fails.push(rid)
  }
  return { pass, total, fails }
}
// 规则元信息（R1-R11 名称 / 是否默认实现）
async function loadRuleMeta() {
  try {
    const s = await agentEvalSet()
    evalRuleMeta.value = s.data.rule_meta || {}
  } catch (e) { /* 不影响跑分 */ }
}

// 规则悬停/原生 title 文案：R8 引用编号真实(防编造)（默认）
function ruleLabel(rid) {
  const m = evalRuleMeta.value[rid]
  return (m?.label || ('R' + rid)) + (m?.default ? '（默认）' : '')
}
function ruleChipClass(m) {
  if (!m) return 'na'
  if (m.fail > 0) return 'bad'
  if (m.pass === 0 && m.na > 0) return 'na'
  return 'ok'
}
function fmtTime(t) {
  if (!t) return '—'
  return String(t).replace('T', ' ').slice(0, 19)
}
// 后端返回毫秒，界面统一按秒展示
function fmtSec(ms) {
  const n = Number(ms)
  return Number.isFinite(n) ? `${(n / 1000).toFixed(1)} s` : '—'
}

// ===== 1.7.3 评估用例管理（增删改 / 启停 / 导入示例） =====
async function loadCases() {
  try {
    const r = await agentEvalCases()
    evalCases.value = r.data.cases
  } catch (e) {
    ElMessage.error('加载评估用例失败')
  }
}
async function openCaseDialog(caseObj) {
  if (caseObj) {
    caseEditId.value = caseObj.id
    caseForm.value = {
      question: caseObj.question,
      type: caseObj.type,
      expect_spec: caseObj.expect_spec || '',
      expect_article_no: caseObj.expect_article_no || '',
      expected_basis: caseObj.expected_basis || '',
      min_sources: caseObj.min_sources || 1,
      enabled: caseObj.enabled,
    }
  } else {
    caseEditId.value = null
    caseForm.value = {
      question: '', type: 'direct',
      expect_spec: '', expect_article_no: '', expected_basis: '',
      min_sources: 1, enabled: true,
    }
  }
  caseDialogVisible.value = true
}
async function saveCase() {
  if (!caseForm.value.question.trim()) return ElMessage.warning('问题不能为空')
  try {
    if (caseEditId.value) {
      await agentEvalCaseUpdate(caseEditId.value, { ...caseForm.value })
      ElMessage.success('已更新用例')
    } else {
      await agentEvalCaseCreate({ ...caseForm.value })
      ElMessage.success('已新增用例')
    }
    caseDialogVisible.value = false
    await loadCases()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '保存失败')
  }
}
async function deleteCase(c) {
  try {
    await ElMessageBox.confirm(`确认删除用例「${c.question}」？`, '删除用例', { type: 'warning' })
  } catch (e) {
    return
  }
  try {
    await agentEvalCaseDelete(c.id)
    ElMessage.success('已删除')
    await loadCases()
  } catch (e) {
    ElMessage.error('删除失败')
  }
}
async function toggleCase(c, v) {
  try {
    await agentEvalCaseUpdate(c.id, { enabled: v })
    c.enabled = v
  } catch (e) {
    ElMessage.error('状态切换失败')
  }
}
async function importSeed() {
  try {
    const r = await agentEvalCaseImport()
    ElMessage.success(`已导入示例 ${r.data.added} 条`)
    await loadCases()
  } catch (e) {
    ElMessage.error('导入失败')
  }
}

// ===== 1.7.3/1.7.4/1.7.5 运行历史 + 双轨人工评价 + 两次运行对比视图 =====
async function loadRuns() {
  try {
    const r = await agentEvalRuns()
    evalRuns.value = r.data.runs
  } catch (e) {
    ElMessage.error('加载运行历史失败')
  }
}
async function setVerdict(id, v) {
  try {
    await agentEvalReview(id, { human_verdict: v })
    ElMessage.success(v === 'approved' ? '已标记：认可' : '已标记：需改进')
    await loadRuns()
  } catch (e) {
    ElMessage.error('人工评价失败')
  }
}
function toggleCompare(id, v) {
  if (v) {
    if (evalCompareSel.value.length >= 2) return
    evalCompareSel.value.push(id)
  } else {
    evalCompareSel.value = evalCompareSel.value.filter((x) => x !== id)
  }
  if (evalCompareSel.value.length === 2) doCompare()
  else evalCompare.value = null
}
async function rerun(id) {
  try {
    await agentEvalRerun(id)
    ElMessage.success('已按当时配置重跑，新记录已写入历史')
    await loadRuns()
  } catch (e) {
    ElMessage.error('重跑失败')
  }
}
async function doCompare() {
  const [idA, idB] = evalCompareSel.value
  try {
    const [ra, rb] = await Promise.all([agentEvalRunDetail(idA), agentEvalRunDetail(idB)])
    const a = ra.data
    const b = rb.data
    const bMap = Object.fromEntries(b.rows.map((r) => [r.id, r]))
    const rows = a.rows.map((r) => {
      const br = bMap[r.id] || {}
      const aAns = r.answer || ''
      const bAns = br.answer || ''
      return { id: r.id, question: r.question, aAnswer: aAns, bAnswer: bAns, diff: aAns.trim() !== bAns.trim() }
    })
    const flips = []
    for (const rid of Object.keys(a.summary.rules_summary || {})) {
      const pa = a.summary.rules_summary[rid].pass
      const pb = (b.summary.rules_summary?.[rid] || {}).pass ?? pa
      if (pa !== pb) flips.push({ rid, kind: pb > pa ? 'ok' : 'bad', pa, pb })
    }
    const ea = a.elapsed_ms || 0
    const eb = b.elapsed_ms || 0
    const degrade = ea > 0 ? Math.max(0, (eb - ea) / ea) : 0
    evalCompare.value = { a, b, rows, flips, elapsed_degrade: degrade }
  } catch (e) {
    ElMessage.error('对比失败')
  }
}

// 点击对比标签：切换逐题判定的检索模式并重跑，定位该模式下哪些题召回失败
function switchMode(m) {
  if (evalLoading.value || evalMode.value === m) return
  evalMode.value = m
  runEval('all')
}

// 把本次评估结果拼成 Markdown，格式与 scripts/eval_rag.py 生成的报告一致
function buildReportMarkdown() {
  const r = evalResult.value
  const s = r.summary
  const vs = r.vector_status || {}
  const mark = (b) => (b ? '✅' : '❌')
  const dash = '—'
  const chunkInfo = vs.chunk_total
    ? `，资料片段 ${vs.chunk_indexed ?? 0}/${vs.chunk_total}`
    : ''
  const lines = [
    '# RAG 评估记录（固定问题集）',
    '',
    `- 评估时间：${nowText()}`,
    `- 向量模型：${vs.model || '-'}（dim=${vs.dim ?? '-'}）`,
    `- 索引状态：条文 ${vs.indexed ?? '-'}/${vs.total ?? '-'}${chunkInfo}`,
    `- 检索参数：K=${r.dataset.top_k}，判定模式=${evalMode.value}（语义 0.55 / 关键词 0.45，语义阈值 0.30）`,
    `- 本次耗时：${r.elapsed_ms} ms`,
    '',
    '## 逐题结果',
    '',
    '| # | 类型 | 问题 | 检索命中 | 有依据回答 | 置信度 | Top1 候选（分数） | 预期依据 |',
    '|---|---|---|---|---|---|---|---|',
  ]
  for (const row of r.rows) {
    lines.push(
      `| ${row.id} | ${typeName(row.type)} | ${row.question} | `
        // 资料外题目本就不该命中依据，命中/有依据两列一律记「—」，由「资料外处理」列判定
        + `${row.out_of_scope ? dash : mark(row.hit)} | `
        + `${row.grounded === null || row.out_of_scope ? dash : mark(row.grounded)} | `
        + `${row.confidence || dash} | ${row.top1} | ${row.expected || dash} |`,
    )
  }
  lines.push(
    '',
    '## 汇总指标',
    '',
    `- 检索命中率：**${pct(s.hit_rate)}**（目标 ≥75%，${s.hit}/${s.answerable}）`,
    `- 有依据回答比例：**${pct(s.grounded_rate)}**（目标 ≥75%，${s.grounded}/${s.answerable}）`,
    `- 资料外问题处理：**${s.oos_ok}/${s.out_of_scope}** 题明确说明资料不足，未伪造引用`,
    `- 机器规则通过率：**${s.machine_pass_rate != null ? pct(s.machine_pass_rate) : '—'}**（11 条质量门禁，其中 1–6 为默认实现）`,
    '',
    '## 机器规则矩阵（11 条质量门禁）',
    '',
    '| 规则 | 说明 | 通过 | 失败 | 不适用 |',
    '|---|---|---|---|---|',
  )
  for (const rid of Object.keys(s.rules_summary || {})) {
    const m = s.rules_summary[rid]
    const meta = evalRuleMeta.value[rid] || {}
    const label = meta.label || ('R' + rid)
    const def = meta.default ? '（默认）' : ''
    lines.push(`| R${rid} | ${label}${def} | ${m.pass} | ${m.fail} | ${m.na} |`)
  }
  lines.push(
    '',
    '> 注：规则 1–6 为通用 RAG 质量门禁的默认实现；R10（概览类不触发深度检索）本系统无深度检索机制，按设计不适用（n/a）。',
    '',
    '## 检索参数对比（同一问题集，仅改 mode）',
    '',
    '| 模式 | 命中题数 | 命中率 | 说明 |',
    '|---|---|---|---|',
  )
  for (const [m, n] of Object.entries(r.compare.modes || {})) {
    lines.push(
      `| ${m} | ${n}/${r.compare.total} | ${pct(n / r.compare.total)} | ${r.compare.desc?.[m] || ''} |`,
    )
  }
  lines.push(
    '',
    '## 已知限制',
    '',
    '- 条文库为演示用节选（32 条），覆盖面有限，资料外问题会明确提示未检索到',
    '- 关键词打分基于中文二字切分，对长术语与别名的召回依赖语义向量补充',
    '- 语义阈值 0.30 用于过滤不可靠召回，过低会引入噪声、过高会漏召同义问法',
    '',
  )
  return lines.join('\n')
}

function downloadReport() {
  const md = buildReportMarkdown()
  const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `RAG评估报告_${nowText().replace(/[: ]/g, '-')}.md`
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
  ElMessage.success('评估报告已导出')
}

const HISTORY_KEY = 'zk_rag_search_history'
const MAX_HISTORY = 30
const history = ref([])

const MODE_NAMES = { hybrid: '融合', vector: '语义', keyword: '关键词' }
const modeName = (m) => MODE_NAMES[m] || m

const modeTip = computed(
  () =>
    ({
      hybrid: '语义 + 关键词融合打分，兼顾字面匹配与语义相似，推荐默认使用',
      vector: '纯向量语义检索：同义改写也能命中，但专有名词可能失准',
      keyword: '纯关键词检索：命中字面必然相关，召回率依赖用词一致',
    })[form.value.mode] || '',
)

function nowText() {
  const d = new Date()
  const p = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
}

// ===== 历史检索记录（本地保存，最多 30 条）=====
function loadHistory() {
  try {
    const raw = localStorage.getItem(HISTORY_KEY)
    history.value = raw ? JSON.parse(raw) || [] : []
  } catch (err) {
    history.value = []
  }
}

function persistHistory() {
  try {
    localStorage.setItem(HISTORY_KEY, JSON.stringify(history.value))
  } catch (err) {
    // 忽略（如隐私模式禁用 localStorage）
  }
}

function saveHistory(question, hits) {
  const q = question.trim()
  const key = `${q}|${form.value.mode}|${form.value.top_k}`
  const exist = history.value.findIndex(
    (h) => `${h.question}|${h.mode}|${h.top_k}` === key,
  )
  if (exist > -1) history.value.splice(exist, 1)
  history.value.unshift({
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    question: q,
    mode: form.value.mode,
    top_k: form.value.top_k,
    hits,
    time: nowText(),
  })
  history.value = history.value.slice(0, MAX_HISTORY)
  persistHistory()
}

// 点击历史：回填参数并立即重跑，同时收起抽屉
function applyHistory(h) {
  histDrawer.value = false
  form.value.question = h.question
  form.value.mode = h.mode
  form.value.top_k = h.top_k
  runSearch()
}

function removeHistory(h) {
  history.value = history.value.filter((x) => x.id !== h.id)
  persistHistory()
}

function clearHistory() {
  ElMessageBox.confirm('确定清空全部检索历史？', '提示', { type: 'warning' })
    .then(() => {
      history.value = []
      persistHistory()
      ElMessage.success('已清空检索历史')
    })
    .catch(() => {})
}

async function runSearch() {
  const q = (form.value.question || '').trim()
  if (!q) {
    ElMessage.warning('请输入检索问题')
    return
  }
  loading.value = true
  try {
    const res = await agentSearch({
      question: q,
      top_k: form.value.top_k,
      mode: form.value.mode,
      source: 'all',
    })
    results.value = res.data?.candidates || []
    searched.value = true
    saveHistory(q, results.value.length)
    if (!results.value.length) ElMessage.info('未召回到候选片段')
  } catch (err) {
    ElMessage.error(err?.response?.data?.detail || '检索失败')
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  loadHistory()
  loadCases()
  loadRuleMeta() // 规则名称（R1-R11）用于悬停与「规则说明」清单
})

// 切到「运行记录」Tab 时拉取历史
watch(evalTab, (t) => {
  if (t === 'runs') loadRuns()
})
</script>

<style scoped>
.agent-search-page {
  padding: 20px;
  max-width: 1280px;
  margin: 0 auto;
}
.page-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 16px;
}
.page-title {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0 0 6px;
  font-size: 20px;
}
.title-ico {
  color: #6b7280;
}
.page-desc {
  margin: 0;
  font-size: 13px;
}
.muted {
  color: #86909c;
}
.head-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}
.search-layout {
  display: grid;
  grid-template-columns: 360px minmax(0, 1fr);
  gap: 16px;
  align-items: stretch; /* 两列严格等高 */
}
/* 合并模式：检索测试折叠为单栏，不再与评估并排抢占空间 */
.search-layout.single {
  grid-template-columns: 1fr;
}
.search-layout.single .result-card {
  height: auto;
  max-height: 460px;
}
.col-left {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}
/* 左列参数卡撑满行高，与右侧结果卡严格等高 */
.param-card {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-height: 0;
}
.param-card :deep(.el-card__body) {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}
/* 召回结果卡：高度锁死，内容在卡片内部滚动——短结果不塌、长结果不撑页 */
.result-card {
  height: 520px;
  display: flex;
  flex-direction: column;
}
.result-card :deep(.el-card__body) {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}
.result-card.is-empty :deep(.el-card__body) {
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}
.card-head {
  display: flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
}
.mode-tip {
  font-size: 12px;
  line-height: 1.6;
  margin-top: 6px;
}

/* 历史检索记录（抽屉内） */
.hist-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  margin-bottom: 10px;
}
.hist-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.hist-item {
  padding: 8px 10px;
  border: 1px solid #eef0f3;
  border-radius: 8px;
  cursor: pointer;
  transition: all 0.2s;
}
.hist-item:hover {
  border-color: #e2e4e8;
  background: #f8fbff;
}
.hist-q {
  font-size: 13px;
  color: #1d2129;
  line-height: 1.5;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.hist-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 4px;
  font-size: 12px;
}
.hist-del {
  margin-left: auto;
  color: #86909c;
}
.hist-del:hover {
  color: #f56c6c;
}

.hit-item {
  padding: 14px;
  border: 1px solid #eef0f3;
  border-radius: 8px;
  margin-bottom: 12px;
  transition: all 0.2s;
}
.hit-item:hover {
  border-color: #e2e4e8;
  background: #f8fbff;
}
.hit-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
}
.hit-title {
  font-size: 14px;
  font-weight: 600;
  color: #1d2129;
}
.hit-scores {
  display: flex;
  gap: 6px;
  margin-bottom: 8px;
  flex-wrap: wrap;
}
.hit-content {
  font-size: 13px;
  line-height: 1.7;
  color: #4e5969;
  white-space: pre-wrap;
  word-break: break-word;
}

/* 用例行展开：左检索候选 / 右评估结论 并排 */
.case-expand {
  display: flex;
  gap: 16px;
  padding: 4px 8px 8px;
}
.expand-col {
  flex: 1 1 0;
  min-width: 0;
}
.expand-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-weight: 600;
  font-size: 13px;
  color: #1d2129;
  margin-bottom: 6px;
  padding-bottom: 4px;
  border-bottom: 1px dashed #e5e6eb;
}
.verdict-row {
  font-size: 13px;
  line-height: 1.9;
}
.verdict-answer {
  margin-top: 6px;
}
.verdict-answer-text {
  font-size: 13px;
  line-height: 1.7;
  color: #4e5969;
  white-space: pre-wrap;
  word-break: break-word;
  background: #f7f8f9;
  border-radius: 6px;
  padding: 6px 8px;
}
.card-head.collapsible {
  display: flex;
  align-items: center;
  justify-content: space-between;
  cursor: pointer;
  user-select: none;
}
.fold-arrow {
  transition: transform 0.2s;
}
.fold-arrow.open {
  transform: rotate(180deg);
}

/* RAG 评估面板 */
.eval-card {
  margin-top: 16px;
}
.eval-head {
  justify-content: space-between;
}
.eval-ctrl {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.eval-k {
  width: 96px;
}
.eval-desc {
  font-size: 12px;
  line-height: 1.7;
  margin-bottom: 12px;
}
/* 逐题跑分进度条 */
.eval-progress {
  background: #f0f4ff;
  border-radius: 8px;
  padding: 10px 14px 12px;
  margin-bottom: 14px;
}
.eval-progress-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  margin-bottom: 8px;
}
.eval-progress-title {
  font-size: 13px;
}
.eval-progress-q {
  font-size: 12px;
  margin-left: 6px;
}
.eval-progress-right {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 12px;
  flex-shrink: 0;
}
.eval-stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 14px;
}
.stat {
  border: 1px solid #eef0f3;
  border-radius: 8px;
  padding: 12px;
  text-align: center;
}
.stat-num {
  font-size: 24px;
  font-weight: 600;
  color: #6b7280;
  line-height: 1.2;
}
.stat-num .unit {
  font-size: 13px;
  font-weight: 400;
  margin-left: 2px;
}
.stat-label {
  font-size: 13px;
  margin-top: 4px;
  color: #1d2129;
}
.stat-sub {
  font-size: 12px;
  margin-top: 2px;
}
.compare-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}
.compare-title {
  font-size: 13px;
  font-weight: 600;
}
.mode-tag {
  cursor: pointer;
  user-select: none;
}
.idx-status {
  font-size: 12px;
  margin-left: auto;
}
.eval-table {
  font-size: 12px;
}
.ok {
  color: #00b42a;
}
.bad {
  color: #f53f3f;
}

.eval-warn {
  margin-bottom: 10px;
  font-size: 12px;
  line-height: 1.5;
  color: #8c6a00;
  background: #fffbe6;
  border-left: 2px solid #f0c020;
  padding: 3px 8px;
  border-radius: 2px;
}
.eval-warn em {
  font-style: normal;
  color: #d4380d;
}

/* 机器规则 chips（紧凑小号，与检索模式对比同一行） */
.meta-divider {
  width: 1px;
  height: 14px;
  background: #e5e6eb;
  margin: 0 4px;
}
.rule-chip {
  display: inline-flex;
  align-items: center;
  font-size: 11px;
  line-height: 18px;
  padding: 0 5px;
  border-radius: 3px;
  border: 1px solid transparent;
  cursor: default;
}
.rule-chip.ok {
  color: #00b42a;
  background: #e8ffea;
  border-color: #b7eb8f;
}
.rule-chip.bad {
  color: #f53f3f;
  background: #ffece8;
  border-color: #ffccc7;
}
.rule-chip.na {
  color: #86909c;
  background: #f2f3f5;
  border-color: #e5e6eb;
}

/* 1.7.3/1.7.5 运行历史抽屉与对比视图 */
.hist-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 10px;
}
.eval-runs-table {
  font-size: 12px;
}

/* 评估用例 Tab：工具条 + 用例表 */
.case-toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}
.case-count {
  font-size: 12px;
}
.case-toolbar-right {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.run-name {
  width: 160px;
}
.case-table {
  font-size: 12.5px;
}
.rule-legend-toggle {
  font-size: 11.5px;
  color: #165dff;
  cursor: pointer;
  user-select: none;
}
.rule-legend-toggle:hover {
  text-decoration: underline;
}
.rule-legend {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 2px 16px;
  margin: 8px 0 4px;
  padding: 8px 10px;
  background: #fafafa;
  border-radius: 4px;
  font-size: 12px;
}
.rule-legend-item {
  display: flex;
  align-items: center;
  gap: 6px;
  line-height: 20px;
}
.rule-legend-label {
  min-width: 150px;
}
.rule-legend-label em {
  font-style: normal;
  color: #86909c;
}
.rule-fails {
  font-size: 10.5px;
  line-height: 1.3;
  margin-top: 1px;
}

/* 停用用例整行淡灰背景（需穿透到单元格） */
.case-table :deep(.case-row-disabled td.el-table__cell) {
  background: #fafafa;
}
/* 操作列按钮紧凑排列，避免因默认 12px 间距换行 */
.case-table :deep(.el-table__cell .el-button + .el-button) {
  margin-left: 6px;
}
.case-table :deep(.case-row-disabled .case-q) {
  color: #a8abb2;
}
.case-q {
  font-size: 13px;
  line-height: 1.4;
}
.case-exp {
  font-size: 11.5px;
  margin-top: 2px;
}
.case-pager {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 10px;
  font-size: 12px;
}
.compare-panel {
  margin-top: 18px;
  border-top: 1px dashed #e5e6eb;
  padding-top: 12px;
}
.cmp-title {
  margin: 0 0 10px;
  font-size: 14px;
}
.cmp-summary {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
  margin-bottom: 10px;
}
.cmp-col {
  border: 1px solid #e5e6eb;
  border-radius: 8px;
  padding: 8px 12px;
  font-size: 12.5px;
  line-height: 1.7;
}
.cmp-h {
  font-weight: 600;
  color: #1d2129;
  margin-bottom: 2px;
}
.cmp-flips {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-bottom: 10px;
  font-size: 12px;
}
.cmp-table {
  font-size: 12px;
}

@media (max-width: 960px) {
  .search-layout {
    grid-template-columns: 1fr;
  }
  .eval-stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .result-card {
    height: 460px;
  }
  .cmp-summary {
    grid-template-columns: 1fr;
  }
}
</style>

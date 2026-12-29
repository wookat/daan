<template>
  <view class="page" :class="{ 'is-detail': tab === 'q' && detail }">
    <wd-segmented ref="seg" :value="tabLabel" :options="tabOpts" class="seg" @change="onTabChange" />

    <!-- 真题列表 -->
    <template v-if="tab === 'q' && !detail">
      <kg-chip-row :model-value="qFavOnly ? -1 : QTYPES.indexOf(qtype)" :options="qtypeChips" class="chips" @update:model-value="setQtype(QTYPES[$event])" />
      <view class="fltbar">
        <kg-tag v-if="paper" tone="brand" class="paper-tag tappable" role="button" :aria-label="'清除套卷筛选：' + paper" @click="clearPaper">{{ paper }} ✕</kg-tag>
        <kg-button :variant="region ? 'secondary' : 'ghost'" size="sm" icon="chevron-down" @click="fltOpen = true">{{ region || '地区' }}</kg-button>
        <kg-button :variant="year ? 'secondary' : 'ghost'" size="sm" icon="chevron-down" @click="fltOpen = true">{{ year || '年份' }}</kg-button>
        <kg-button :variant="qFavOnly ? 'secondary' : 'ghost'" size="sm" icon="star" :aria-pressed="qFavOnly ? 'true' : 'false'" @click="toggleQFavOnly">收藏{{ qFavIds.length ? ' ' + qFavIds.length : '' }}</kg-button>
        <kg-button variant="secondary" size="sm" icon="sparkles" @click="openFreeSheet">自由题批改</kg-button>
        <view class="grow"></view>
        <kg-button v-if="fltCount || paper || qtype !== '全部' || qFavOnly" variant="text" size="sm" @click="clearFlt">重置</kg-button>
      </view>

      <!-- 套卷模拟估分汇总条（筛选具体套卷时展示） -->
      <kg-card v-if="paper && paperSummary && paperSummary.total_questions > 0" class="paper-sum">
        <view class="ps-top">
          <text class="ps-title">{{ paperSummary.paper }} · 整卷进度</text>
          <text class="ps-stat num">已完成 {{ paperSummary.done_questions }} / {{ paperSummary.total_questions }} 题</text>
        </view>
        <view class="ps-mid">
          <text class="ps-score num" v-if="paperSummary.done_questions > 0">
            实得 {{ paperSummary.earned_score }} / {{ paperSummary.graded_max }} 分（折合整卷约 {{ paperSummary.estimated_total }} / {{ paperSummary.paper_max }} 分）
          </text>
          <text v-else class="ps-hint">整卷满分 {{ paperSummary.paper_max }} 分，逐题作答并批改后自动汇总整卷估分</text>
        </view>
      </kg-card>

      <kg-sheet v-model="fltOpen" title="筛选">
        <view class="sheet-body">
          <text v-if="years.length" class="sheet-k">年份</text>
          <kg-chip-row v-if="years.length" :model-value="year" :options="yearChips" size="sm" @update:model-value="setYear" />
          <text v-if="regions.length" class="sheet-k">地区</text>
          <wd-radio-group v-if="regions.length" :model-value="region" shape="button" @change="onRegionChange">
            <wd-radio value="">全部</wd-radio>
            <wd-radio v-for="r in regions" :key="r" :value="r">{{ r }}</wd-radio>
          </wd-radio-group>
        </view>
        <template #footer>
          <view class="sheet-foot">
            <kg-button variant="ghost" size="lg" @click="clearFlt">重置</kg-button>
            <kg-button variant="primary" size="lg" class="grow" @click="fltOpen = false">查看 {{ qTotal }} 道题</kg-button>
          </view>
        </template>
      </kg-sheet>

      <kg-skeleton v-if="loading" preset="cards" />
      <kg-empty-state
        v-else-if="qErr"
        icon="wifi-off"
        :title="'加载失败：' + qErr"
        cta-text="重试"
        @cta="loadQs()"
      />
      <kg-empty-state
        v-else-if="!shownQs.length"
        icon="pen-line"
        :title="qFavOnly ? '还没有收藏真题' : '暂无题目'"
        :desc="qFavOnly ? '点题目右上角星标收藏，收藏的题会汇总在这里' : '换个题型或年份试试，更多真题陆续上线'"
        :cta-text="qFavOnly || fltCount || paper || qtype !== '全部' ? '查看全部真题' : ''"
        @cta="clearFlt"
      />
      <view v-else class="qgrid kg-cards">
        <kg-card v-for="q in shownQs" :key="q.id" clickable class="q-item" @click="openQ(q.id)">
          <view class="q-top">
            <view class="q-tags">
              <kg-tag tone="brand">{{ q.qtype }}</kg-tag>
              <kg-tag v-if="q.paper" tone="neutral" class="tappable" role="button" :aria-label="'只看本套卷：' + q.paper" @click.stop="applyPaper(q.paper)">{{ q.paper }}</kg-tag>
              <text v-else class="q-paper">{{ q.exam_year + ' · ' + (q.exam_region || '') }}</text>
            </view>
            <view class="star-btn" role="button" :aria-label="qFavIds.includes(q.id) ? '取消收藏本题' : '收藏本题'" @click.stop="toggleQFav(q)">
              <l-icon name="star" :size="20" :tone="qFavIds.includes(q.id) ? 'warn' : 'faint'" :fill="qFavIds.includes(q.id) ? 'currentColor' : 'none'" />
            </view>
          </view>
          <text class="q-text ellip3">{{ q.question }}</text>
          <view class="q-foot">
            <text class="q-meta">{{ qMeta(q.question) }}</text>
            <kg-button variant="secondary" size="sm" icon="chevron-right" @click.stop="openQ(q.id)">作答</kg-button>
          </view>
        </kg-card>
      </view>
      <kg-button v-if="!loading && !qErr && !qFavOnly && !qEnd && qs.length >= 20" variant="secondary" size="md" block class="more" @click="loadMore">加载更多</kg-button>
    </template>

    <!-- 真题详情 / 作答（≥768px 双栏独立滚动；材料卡外壳与标题固定，仅内部文本滚动） -->
    <template v-if="tab === 'q' && detail">
      <kg-button variant="text" size="sm" icon="chevron-left" class="back" @click="detail = null">返回列表</kg-button>
      <view class="d-cols">
        <view class="d-col d-col-l" :style="splitH ? { height: splitH + 'px' } : {}">
          <kg-card class="d-card d-card-l">
            <view class="d-l-hd">
              <text class="q-paper d-paper">{{ detail.paper || (detail.exam_year + ' · ' + (detail.exam_region || '')) }}</text>
              <view class="q-meta-bar">
                <view class="q-tags">
                  <kg-tag tone="brand">{{ detail.qtype }}</kg-tag>
                  <kg-tag v-if="detail.rubric_meta && detail.rubric_meta.max_score" tone="neutral">满分 {{ detail.rubric_meta.max_score }} 分</kg-tag>
                  <kg-tag v-if="detail.rubric_meta && detail.rubric_meta.doc_type" tone="neutral">{{ detail.rubric_meta.doc_type }}</kg-tag>
                  <kg-tag v-if="referencedMatNos.length && referencedMatNos.length <= 3" tone="neutral">依据材料 {{ referencedMatNos.join('、') }}</kg-tag>
                </view>
                <view class="q-meta-acts">
                  <view class="star-btn" role="button" :aria-label="qFavIds.includes(detail.id) ? '取消收藏本题' : '收藏本题'" @click="toggleQFav(detail)">
                    <l-icon name="star" :size="20" :tone="qFavIds.includes(detail.id) ? 'warn' : 'faint'" :fill="qFavIds.includes(detail.id) ? 'currentColor' : 'none'" />
                  </view>
                  <kg-button variant="text" size="sm" icon="copy" aria-label="复制本题链接" @click="copyQLink">复制链接</kg-button>
                </view>
              </view>
            </view>
            <scroll-view scroll-y class="d-l-body" :scroll-into-view="matScrollId" scroll-with-animation :show-scrollbar="false">
              <view :key="detail.id" :class="'kg-q-enter-' + navDir">
                <text class="d-h">作答要求</text>
                <text class="d-q">{{ detail.question }}</text>
                <view class="d-toggle" role="button" :aria-expanded="showMat ? 'true' : 'false'" @click="showMat = !showMat">
                  <text class="d-h">给定资料</text>
                  <view class="mat-hd-r">
                    <text v-if="activeQuote" class="mat-clr" role="button" @click.stop="clearQuoteHighlight">清除高亮</text>
                    <l-icon name="chevron-down" :size="20" tone="muted" class="fold-ico" :class="{ flip: showMat }" />
                  </view>
                </view>
                <kg-collapse :open="showMat">
                  <view v-if="highlightedMaterialSections.length" class="mat-secs">
                    <view
                      v-for="sec in highlightedMaterialSections"
                      :id="'mat-sec-' + sec.no"
                      :key="sec.no"
                      class="mat-sec"
                      :class="{ 'is-ref': isReferencedMat(sec.no), 'is-hit': activeMatNo && activeMatNo === sec.no }"
                    >
                      <view class="mat-sec-hd">
                        <text class="mat-sec-t">{{ sec.title }}</text>
                        <text v-if="isReferencedMat(sec.no)" class="mat-sec-tag">本题依据</text>
                      </view>
                      <view class="d-mat">
                        <template v-for="(part, pi) in sec.parts" :key="pi">
                          <text v-if="part.hit" :id="part.firstHit ? 'mat-hl-hit' : undefined" class="mat-hl">{{ part.text }}</text>
                          <text v-else>{{ part.text }}</text>
                        </template>
                      </view>
                    </view>
                  </view>
                  <text v-else class="d-mat">{{ detail.material }}</text>
                </kg-collapse>
              </view>
            </scroll-view>
          </kg-card>
          <view v-if="qNav.idx >= 0 && qNav.total > 1" class="d-nav">
            <kg-button variant="ghost" size="md" icon="chevron-left" :disabled="!qNav.prevId" aria-label="上一题" @click="qNav.prevId && openQ(qNav.prevId, 'prev')">上一题</kg-button>
            <text class="d-nav-pos num">{{ qNav.idx + 1 }} / {{ qNav.total }}</text>
            <kg-button variant="ghost" size="md" :disabled="!qNav.nextId" aria-label="下一题" @click="qNav.nextId && openQ(qNav.nextId, 'next')">下一题</kg-button>
          </view>
        </view>
        <view class="d-col d-col-r" :style="splitH ? { height: splitH + 'px' } : {}">
          <kg-card class="d-card d-card-r">
            <!-- 作答头固定不滚：长文作答时字数统计始终可见 -->
            <view class="d-ans-h">
              <text class="d-h">我的作答</text>
              <text v-if="qWordLim" class="d-save num" :class="qWordSt">{{ myAnswer ? ((draftSyncErr ? '云同步失败 · ' : '已保存 · ') + answerChars + ' / 限' + qWordLim.label + (qWordSt === 'over' ? '（超 ' + (answerChars - qWordLim.max) + ' 字）' : (qWordSt === 'under' ? '（还差 ' + (qWordLim.min - answerChars) + ' 字）' : ''))) : '限' + qWordLim.label }}</text>
              <text v-else-if="myAnswer" class="d-save">{{ draftSyncErr ? '云同步失败（已存本机）' : '已自动保存' }} · <text class="num">{{ answerChars }}</text> 字</text>
            </view>
            <scroll-view scroll-y class="d-ans-body" :show-scrollbar="false">
              <!-- 草稿云同步失败轻量提示 -->
              <view v-if="draftSyncErr" class="draft-warn">
                <text class="draft-warn-t">草稿云同步失败，已保留在本机</text>
                <text class="draft-warn-act" role="button" @click="detail && pushDraft(detail.id)">重试同步</text>
              </view>

              <!-- 仿考场工具条：手写拍照 OCR / 倒计时 / 大作文立意提纲速审 -->
              <view class="sl-tools">
                <kg-button variant="secondary" size="sm" icon="camera" :loading="ocrLoading" :disabled="ocrLoading" @click="pickOcrPhoto">{{ ocrLoading ? '识别中…' : '拍照手写稿' }}</kg-button>
                <kg-button :variant="timerRunning ? 'secondary' : 'ghost'" size="sm" icon="timer" @click="toggleTimer">{{ timerRunning ? '暂停 ' : '' }}{{ timerText }}</kg-button>
                <kg-button v-if="timerDirty" variant="text" size="sm" icon="rotate-ccw" aria-label="重置计时" @click="resetTimer">重置</kg-button>
                <kg-button v-if="isDetailEssay" :variant="outlineOpen ? 'secondary' : 'ghost'" size="sm" icon="lightbulb" @click="toggleOutlineOpen">立意提纲速审</kg-button>
              </view>

              <!-- 重进已批题智能衔接提示条 -->
              <view v-if="matchedLastHist" class="resume-bar">
                <text class="resume-bar-t">
                  上次已批<template v-if="matchedLastHist.score !== null && matchedLastHist.score !== undefined && matchedLastHist.max_score"> · {{ matchedLastHist.score }}/{{ matchedLastHist.max_score }} 分</template><template v-if="matchedLastHist.band">（{{ matchedLastHist.band }}）</template>
                </text>
                <view class="resume-bar-acts">
                  <kg-button variant="secondary" size="sm" @click="viewLastGraded(matchedLastHist)">查看上次报告</kg-button>
                  <kg-button variant="ghost" size="sm" @click="startRewriteFromLast(matchedLastHist)">基于上次开始二改</kg-button>
                </view>
              </view>

              <!-- 手写 OCR 核对提示条 -->
              <view v-if="ocrInfo" class="ocr-bar">
                <view class="ocr-top">
                  <text class="ocr-t">手写识别完成（卷面 {{ ocrInfo.neatness_score }}/5）· {{ ocrInfo.neatness_note }}</text>
                  <text class="ocr-close" role="button" @click="ocrInfo = null">知道了</text>
                </view>
                <view v-if="ocrInfo.uncertain_spans && ocrInfo.uncertain_spans.length" class="ocr-spans">
                  <text class="ocr-k">请核对疑似模糊字词：</text>
                  <text v-for="(sp, si) in ocrInfo.uncertain_spans" :key="si" class="ocr-chip">「{{ sp.word }}」{{ sp.suggestion ? '(' + sp.suggestion + ')' : '' }}</text>
                </view>
              </view>

              <!-- 大作文先审立意与提纲面板（5秒防跑题） -->
              <view v-if="isDetailEssay && outlineOpen" class="ol-box">
                <text class="ol-h">大作文立意与提纲速审（动笔前 5 秒防跑题）</text>
                <input v-model="outlineForm.title" class="note-input" placeholder="拟题（选填）" maxlength="80" @input="persistOutline()" />
                <input v-model="outlineForm.thesis" class="note-input" placeholder="核心总论点（必填，一句话点题）" maxlength="200" @input="persistOutline()" />
                <input v-model="outlineForm.sub1" class="note-input" placeholder="分论点 1" maxlength="160" @input="persistOutline()" />
                <input v-model="outlineForm.sub2" class="note-input" placeholder="分论点 2" maxlength="160" @input="persistOutline()" />
                <input v-model="outlineForm.sub3" class="note-input" placeholder="分论点 3（选填）" maxlength="160" @input="persistOutline()" />
                <kg-button variant="secondary" size="md" block :loading="outlineLoading" :disabled="outlineLoading" @click="submitOutlineCheck">{{ outlineLoading ? '正在审定立意…' : '速审立意与结构' }}</kg-button>
                <view v-if="outlineRes" class="ol-res">
                  <view class="ol-res-top">
                    <kg-tag :tone="outlineTone(outlineRes.verdict)">{{ outlineRes.verdict }}</kg-tag>
                    <kg-tag tone="brand">{{ outlineRes.predicted_band }}</kg-tag>
                  </view>
                  <text v-if="outlineRes.thesis_comment" class="ol-line">总论点：{{ outlineRes.thesis_comment }}</text>
                  <text v-if="outlineRes.title_comment" class="ol-line">标题：{{ outlineRes.title_comment }}</text>
                  <text v-if="outlineRes.logic_structure" class="ol-line">结构：{{ outlineRes.logic_structure }}</text>
                  <view v-for="sf in (outlineRes.sub_theses_feedback || [])" :key="sf.index" class="ol-sub">
                    <text class="ol-sub-t">分论点{{ sf.index }}：{{ sf.comment }}</text>
                  </view>
                  <view v-if="outlineRes.improved_outline" class="ol-imp">
                    <text class="ol-imp-h">优化提纲参考</text>
                    <text class="ol-line">标题：{{ outlineRes.improved_outline.title }}</text>
                    <text class="ol-line">总论点：{{ outlineRes.improved_outline.thesis }}</text>
                    <text v-for="(st, sti) in (outlineRes.improved_outline.sub_theses || [])" :key="sti" class="ol-line">{{ sti + 1 }}. {{ st }}</text>
                    <kg-button variant="text" size="sm" @click="applyOutlineToEditor">填入作答框作为骨架 ›</kg-button>
                  </view>
                </view>
              </view>

              <!-- 二改提分模式常驻漏点提示条 -->
              <view v-if="rewriteParentId" class="rw-bar">
                <view class="rw-top">
                  <text class="rw-title">二改提分模式<template v-if="rewritePrevScore !== null && rewritePrevScore !== undefined">（对照上次 {{ rewritePrevScore }} 分）</template>{{ rewriteMissed.length ? '· 重点补齐：' : '· 对照上次批改润色后提交计算涨分' }}</text>
                  <text class="rw-exit" role="button" @click="exitRewrite">退出二改</text>
                </view>
                <view v-if="rewriteMissed.length" class="rw-chips">
                  <text v-for="(mp, mi) in rewriteMissed" :key="mp.id || mi" class="rw-chip" role="button" @click="mp.source_quote && onLocateQuote({ quote: mp.source_quote, materialNo: mp.material_no })">
                    {{ mp.status === 'miss' ? '漏' : '补' }}·{{ mp.category }}
                  </text>
                </view>
              </view>

              <textarea v-model="myAnswer" class="d-ta" :maxlength="3500" :focus="ansFocus" placeholder="在此作答（或点上方「拍照手写稿」导入方格纸照片），提交后 AI 对照给定资料逐条按采分点批改。草稿自动保存，换设备可续写" placeholder-style="color: var(--ink-4)" auto-height @blur="ansFocus = false" @input="saveDraft" />
              <kg-button variant="primary" size="lg" block :disabled="grading || !myAnswer.trim()" :loading="grading" class="grade-btn" @click="grade">{{ grading ? 'AI 阅卷批改中…' : (rewriteParentId ? '提交二改重批（计算涨分）' : '提交 AI 批改') }}</kg-button>
              <view v-if="showSyncTip" class="sl-sync" role="button" @click="goSyncLogin">
                <l-icon name="cloud" :size="16" tone="brand-text" />
                <text class="sl-sync-t">登录账号，申论草稿与 AI 批改记录多端永久同步</text>
                <text class="sl-sync-go">去登录 ›</text>
              </view>

              <!-- 申论批改 2.0 结构化可视化报告 -->
              <shenlun-grade-panel
                v-if="grading || gradeError || gradeReport || gradeResult"
                :grading="grading"
                :precheck="gradePrecheck"
                :thinking-secs="gradeThinkingSecs"
                :error-text="gradeError"
                :report="gradeReport"
                :fallback-text="gradeResult"
                :recommended-materials="recMaterials"
                :saved-mat-ids="savedMatIds"
                :saving-mat-id="savingMatId"
                @locate-quote="onLocateQuote"
                @start-rewrite="startRewrite()"
                @save-material-note="saveMaterialAsNote"
                @retry="grade"
                @browse-materials="goBrowseMaterials"
              />

              <!-- 一稿 vs 二稿逐句差异对比（仅查看二改记录且找到父稿时展示） -->
              <view v-if="rewriteDiff" class="diff-card">
                <view class="d-toggle diff-hd" role="button" :aria-expanded="showDiff ? 'true' : 'false'" @click="showDiff = !showDiff">
                  <view class="diff-hd-l">
                    <text class="d-h">一稿 vs 二稿逐句差异对比</text>
                    <text class="diff-stat num">+{{ rewriteDiff.added }} 增 · -{{ rewriteDiff.removed }} 删</text>
                  </view>
                  <l-icon name="chevron-down" :size="20" tone="muted" class="fold-ico" :class="{ flip: showDiff }" />
                </view>
                <kg-collapse :open="showDiff">
                  <view class="diff-list">
                    <view v-for="(row, ri) in rewriteDiff.rows" :key="ri" class="diff-row" :class="'is-' + row.type">
                      <text class="diff-mark">{{ row.type === 'add' ? '+' : (row.type === 'del' ? '−' : '·') }}</text>
                      <text class="diff-txt">{{ row.text }}</text>
                    </view>
                  </view>
                </kg-collapse>
              </view>

              <view v-if="history.length" class="d-toggle" role="button" :aria-expanded="showHist ? 'true' : 'false'" @click="showHist = !showHist">
                <text class="d-h">历史作答（{{ history.length }}）</text>
                <l-icon name="chevron-down" :size="20" tone="muted" class="fold-ico" :class="{ flip: showHist }" />
              </view>
              <kg-collapse :open="showHist">
                <view v-for="h in history" :key="h.id" class="hist-item" role="button" title="还原这次作答与批改" @click="applyHist(h)">
                  <view class="hist-top">
                    <text class="hist-time num">{{ fmtTime(h.created_at) }}</text>
                    <view class="hist-tags">
                      <kg-tag v-if="h.score !== null && h.score !== undefined && h.max_score" tone="brand">{{ h.score }}/{{ h.max_score }}分</kg-tag>
                      <kg-tag v-if="h.band" tone="neutral">{{ h.band }}</kg-tag>
                      <kg-tag v-if="h.mode === 'rewrite'" tone="info">二改</kg-tag>
                      <kg-tag v-if="recordScoreDelta(h, history) !== null" :tone="recordScoreDelta(h, history) > 0 ? 'ok' : 'neutral'">{{ fmtDelta(recordScoreDelta(h, history)) }}</kg-tag>
                    </view>
                  </view>
                  <text class="hist-ans ellip3">{{ h.answer }}</text>
                  <text v-if="h.result" class="hist-res ellip3">{{ h.result }}</text>
                </view>
              </kg-collapse>
              <view class="d-toggle ref" role="button" :aria-expanded="showRef ? 'true' : 'false'" @click="showRef = !showRef">
                <text class="d-h ref-t">{{ showRef ? '收起参考要点' : '写完再看 · 参考要点' }}</text>
                <l-icon name="chevron-down" :size="20" tone="brand-text" class="fold-ico" :class="{ flip: showRef }" />
              </view>
              <kg-collapse :open="showRef">
                <text class="d-ref">{{ detail.reference }}</text>
                <view v-if="detail.rubric && detail.rubric.sample_answer" class="ref-sample">
                  <text class="ref-sub-h">答题卡满分示范</text>
                  <text class="d-ref">{{ detail.rubric.sample_answer }}</text>
                </view>
                <view v-if="detail.rubric && detail.rubric.points && detail.rubric.points.length" class="ref-pts">
                  <text class="ref-sub-h">结构化采分点清单（共 {{ detail.rubric.points.length }} 项）</text>
                  <view v-for="rp in detail.rubric.points" :key="rp.id" class="ref-pt-line">
                    <text class="ref-pt-k num">{{ rp.id }}（{{ rp.weight }}分）</text>
                    <text class="ref-pt-v">{{ rp.category }}：{{ rp.summary }}</text>
                  </view>
                </view>
                <text v-if="detail.notes" class="d-notes">{{ detail.notes }}</text>
              </kg-collapse>
            </scroll-view>
          </kg-card>
        </view>
      </view>
    </template>

    <!-- 素材/范文 -->
    <template v-if="tab === 'm'">
      <view class="fltbar m-fltbar">
        <kg-chip-row :model-value="favOnly ? -1 : MTYPES.indexOf(mtype)" :options="mtypeChips" class="chips m-chips" @update:model-value="setMtype(MTYPES[$event])" />
        <view class="m-flt-act">
          <kg-button v-if="mtype === '我的笔记'" variant="secondary" size="sm" icon="square-pen" @click="openNoteForm()">写笔记</kg-button>
          <kg-button v-else-if="mtype !== '热点'" :variant="favOnly ? 'secondary' : 'ghost'" size="sm" icon="star" :aria-pressed="favOnly ? 'true' : 'false'" @click="toggleFavOnly">收藏{{ favIds.length ? ' ' + favIds.length : '' }}</kg-button>
        </view>
      </view>
      <kg-skeleton v-if="loading" preset="cards" />
      <kg-empty-state
        v-else-if="mErr"
        icon="wifi-off"
        :title="'加载失败：' + mErr"
        cta-text="重试"
        @cta="loadMats()"
      />
      <!-- 热点：内涵/角度/金句 三段式（归入 loading/mErr 之后的同一条件链，防止加载中骨架屏与「暂无素材」同屏渲染） -->
      <template v-else-if="mtype === '热点'">
        <kg-empty-state v-if="!hots.length" icon="book-open" title="暂无热点素材" desc="按「内涵/角度/金句」整理的热点将陆续上线" />
        <view v-else class="mgrid kg-cards">
          <kg-card v-for="g in hots" :key="g.topic" class="m-item">
            <view class="q-top" role="button" @click="expanded = expanded === 'h' + g.topic ? 0 : 'h' + g.topic">
              <text class="m-topic">{{ g.topic }}</text>
              <l-icon name="chevron-down" :size="16" tone="faint" class="fold-ico" :class="{ flip: expanded === 'h' + g.topic }" />
            </view>
            <kg-collapse :open="expanded === 'h' + g.topic">
              <view v-for="seg in hotSegRows(g)" :key="seg.name" class="hot-seg">
                <text class="hot-seg-name">{{ seg.name }}</text>
                <view v-for="m in seg.items" :key="m.id" class="hot-line">
                  <text class="hot-line-t">{{ m.content }}</text>
                  <view class="star-btn" role="button" @click="toggleFav(m)">
                    <l-icon name="star" :size="16" :tone="favIds.includes(m.id) ? 'warn' : 'faint'" :fill="favIds.includes(m.id) ? 'currentColor' : 'none'" />
                  </view>
                </view>
              </view>
              <view v-if="g.others && g.others.length" class="hot-seg">
                <text class="hot-seg-name hot-more" role="button" @click="hotOthers[g.topic] = !hotOthers[g.topic]">其他 {{ g.others.length }} 条 {{ hotOthers[g.topic] ? '收起' : '展开' }}</text>
                <template v-if="hotOthers[g.topic]">
                  <view v-for="m in g.others" :key="m.id" class="hot-line">
                    <text class="hot-line-t">{{ m.type }}·{{ m.content }}</text>
                    <view class="star-btn" role="button" @click="toggleFav(m)">
                      <l-icon name="star" :size="16" :tone="favIds.includes(m.id) ? 'warn' : 'faint'" :fill="favIds.includes(m.id) ? 'currentColor' : 'none'" />
                    </view>
                  </view>
                </template>
              </view>
            </kg-collapse>
          </kg-card>
        </view>
        <kg-button v-if="!hotEnd && hots.length >= 20" variant="secondary" size="md" block class="more" @click="loadMoreMat">加载更多</kg-button>
      </template>

      <!-- 我的笔记 -->
      <template v-else-if="mtype === '我的笔记'">
        <kg-empty-state v-if="!notes.length" icon="square-pen" title="还没有笔记" desc="自己的金句、案例、写作框架记在这里，和素材库放在一起" cta-text="写一条" @cta="openNoteForm()" />
        <view v-else class="mgrid kg-cards">
          <kg-card v-for="n in notes" :key="n.id" class="m-item">
            <view class="q-top">
              <text class="m-topic">{{ n.title || n.topic || '笔记' }}</text>
              <text class="hist-time num">{{ fmtTime(n.updated_at || n.created_at) }}</text>
            </view>
            <text v-if="n.topic && n.title" class="note-topic">{{ n.topic }}</text>
            <text class="m-content">{{ n.content }}</text>
            <view class="m-foot">
              <view class="grow"></view>
              <kg-button variant="text" size="sm" icon="square-pen" @click="openNoteForm(n)">编辑</kg-button>
              <kg-button variant="text" size="sm" @click="delNote(n)">删除</kg-button>
            </view>
          </kg-card>
        </view>
      </template>

      <kg-empty-state
        v-else-if="!shownMats.length"
        icon="book-open"
        :title="favOnly ? '还没有收藏素材' : '暂无素材'"
        :desc="favOnly ? '点素材右上角星标收藏，方便写作时随手翻' : '换个类型看看，金句/案例/范文陆续补充'"
        :cta-text="favOnly || mtype !== '全部' ? '查看全部素材' : ''"
        @cta="setMtype('全部')"
      />
      <template v-else>
        <view class="mgrid kg-cards">
          <kg-card v-for="m in shownMats" :key="m.id" class="m-item">
            <view class="q-top">
              <view class="q-tags">
                <text class="m-topic">{{ m.topic }}</text>
                <kg-tag v-if="m.id === hitMid" tone="warn">搜索命中</kg-tag>
              </view>
              <view class="q-top-r">
                <kg-tag tone="neutral">{{ m.type }}</kg-tag>
                <view class="star-btn" role="button" :aria-label="favIds.includes(m.id) ? '取消收藏' : '收藏素材'" @click="toggleFav(m)">
                  <l-icon name="star" :size="20" :tone="favIds.includes(m.id) ? 'warn' : 'faint'" :fill="favIds.includes(m.id) ? 'currentColor' : 'none'" />
                </view>
              </view>
            </view>
            <text class="m-content" :class="{ ellip3: expanded !== m.id }" @click="expanded = expanded === m.id ? 0 : m.id">{{ m.content }}</text>
            <view class="m-foot">
              <text v-if="m.source" class="m-src ellip">出处：{{ m.source }}</text>
              <view class="grow"></view>
              <kg-button variant="text" size="sm" icon="copy" :aria-label="'复制素材链接：' + m.topic" @click="copyMatLink(m)">复制链接</kg-button>
            </view>
          </kg-card>
        </view>
        <kg-button v-if="!favOnly && !mEnd && mats.length >= 20" variant="secondary" size="md" block class="more" @click="loadMoreMat">加载更多</kg-button>
      </template>
    </template>

    <!-- 作答记录 -->
    <template v-if="tab === 'r'">
      <kg-skeleton v-if="recLoading" preset="cards" />
      <kg-empty-state
        v-else-if="rErr"
        icon="wifi-off"
        :title="'加载失败：' + rErr"
        cta-text="重试"
        @cta="loadRecs()"
      />
      <kg-empty-state
        v-else-if="!recs.length"
        icon="square-pen"
        title="还没有作答记录"
        desc="去题库作答并提交 AI 批改后，作答与批改结果会自动保存在这里"
        cta-text="去题库作答"
        @cta="tapQ"
      />
      <view v-else class="rgrid kg-cards">
        <kg-card v-for="r in recs" :key="r.id" class="r-item" clickable @click="openRec(r)">
          <view class="q-top">
            <text class="hist-time num">{{ fmtTime(r.created_at) }}</text>
            <view class="hist-tags">
              <kg-tag v-if="r.score !== null && r.score !== undefined && r.max_score" tone="brand">{{ r.score }}/{{ r.max_score }}分</kg-tag>
              <kg-tag v-if="r.band" tone="neutral">{{ r.band }}</kg-tag>
              <kg-tag v-if="r.mode === 'rewrite'" tone="info">二改</kg-tag>
              <kg-tag v-if="recordScoreDelta(r, recs) !== null" :tone="recordScoreDelta(r, recs) > 0 ? 'ok' : 'neutral'">{{ fmtDelta(recordScoreDelta(r, recs)) }}</kg-tag>
              <kg-tag tone="brand">{{ r.qtype || '申论' }}</kg-tag>
            </view>
          </view>
          <text class="q-text link" role="link" @click.stop="openRec(r)">{{ r.question || '（题目已下线）' }}</text>
          <text class="m-content" :class="{ ellip3: expanded !== 'r' + r.id }" @click.stop="expanded = expanded === 'r' + r.id ? 0 : 'r' + r.id">{{ '【我的作答】\n' + r.answer + (r.result ? '\n\n【批改结果】\n' + r.result : '') }}</text>
          <text class="rec-cta">点卡片还原「材料 + 作答 + 批改」完整界面 ›</text>
        </kg-card>
      </view>
    </template>

    <!-- 自由题 / 外部模考题批改弹窗 -->
    <kg-sheet v-model="freeForm.open" title="自由题 / 外部模考批改" size="lg" aria-label="自由题批改">
      <view class="note-form">
        <view v-if="freeReport || freeResult" class="free-fold-bar" role="button" :aria-expanded="freeInputCollapsed ? 'false' : 'true'" @click="freeInputCollapsed = !freeInputCollapsed">
          <text class="free-fold-t">{{ freeInputCollapsed ? '展开 / 编辑题目与作答' : '收起题目与作答输入区' }}</text>
          <l-icon name="chevron-down" :size="16" tone="brand-text" class="fold-ico" :class="{ flip: !freeInputCollapsed }" />
        </view>
        <view v-show="!freeInputCollapsed" class="free-inputs">
          <text class="sheet-k">选择题型</text>
          <kg-chip-row :model-value="FREE_QTYPES.indexOf(freeForm.qtype)" :options="freeQtypeChips" size="sm" @update:model-value="onFreeQtypeChange($event)" />
          <view class="free-nums">
            <input v-model="freeForm.maxScore" class="note-input grow" type="number" :placeholder="freeForm.qtype === '大作文' ? '满分（如 40）' : '满分（如 20）'" @input="saveFreeDraft" />
            <input v-model="freeForm.wordLimit" class="note-input grow" type="number" :placeholder="freeForm.qtype === '大作文' ? '总字数上限（如 1200）' : '限字（如 250）'" @input="saveFreeDraft" />
          </view>
          <text class="sheet-k">题目要求（必填）</text>
          <textarea v-model="freeForm.question" class="note-ta" placeholder="粘贴任意模考题干与作答要求…" maxlength="1500" @input="saveFreeDraft" />
          <text class="sheet-k">给定资料（强烈建议粘贴，以便按原词采分）</text>
          <textarea v-model="freeForm.material" class="note-ta" placeholder="粘贴对应给定资料段落…" maxlength="12000" @input="saveFreeDraft" />
          <text class="sheet-k">我的作答（必填 · <text class="num">{{ freeAnswerChars }}</text> 字）</text>
          <textarea v-model="freeForm.answer" class="note-ta" placeholder="粘贴或输入你的作答…" :maxlength="3500" @input="saveFreeDraft" />
          <kg-button variant="primary" size="lg" block :disabled="freeGrading" :loading="freeGrading" @click="submitFreeGrade">{{ freeGrading ? 'AI 批改中…' : '立即按采分点批改' }}</kg-button>
        </view>
        <shenlun-grade-panel
          v-if="freeGrading || freeGradeError || freeReport || freeResult"
          :grading="freeGrading"
          :precheck="freePrecheck"
          :thinking-secs="freeThinkingSecs"
          :error-text="freeGradeError"
          :report="freeReport"
          :fallback-text="freeResult"
          :allow-rewrite="false"
          :can-locate-quote="Boolean(freeForm.material && freeForm.material.trim())"
          :saved-mat-ids="savedMatIds"
          :saving-mat-id="savingMatId"
          @locate-quote="onFreeLocateQuote"
          @retry="submitFreeGrade"
          @save-material-note="saveMaterialAsNote"
          @browse-materials="goBrowseMaterials"
        />
      </view>
    </kg-sheet>

    <!-- 写/编辑笔记 -->
    <kg-sheet v-model="noteForm.open" :title="noteForm.id ? '编辑笔记' : '写笔记'">
      <view class="note-form">
        <text class="sheet-k">主题（选填）</text>
        <input v-model="noteForm.topic" class="note-input" placeholder="如：基层治理" maxlength="60" />
        <text class="sheet-k">标题（选填）</text>
        <input v-model="noteForm.title" class="note-input" placeholder="如：万能开头句式" maxlength="60" />
        <text class="sheet-k">内容</text>
        <textarea v-model="noteForm.content" class="note-ta" placeholder="自己的金句、案例、框架…" maxlength="3000" />
        <kg-button variant="primary" size="lg" block :disabled="noteSaving" :loading="noteSaving" @click="saveNote">{{ noteSaving ? '保存中…' : '保存' }}</kg-button>
      </view>
    </kg-sheet>

    <kg-confirm-sheet
      :model-value="!!delNoteTarget"
      title="删除这条笔记？"
      desc="删除后不可恢复"
      confirm-text="删除笔记"
      cancel-text="留着"
      danger
      @confirm="confirmDelNote"
      @cancel="delNoteTarget = null"
    />
    <kg-undo-bar />
  </view>
</template>

<script>
import { fmtYMDHM } from '../../utils/fmt.js';
import { request, anonUid, snapPeek, hasAccessCode, fetchAccessInfo, promptAccessCode, getAuthUser, trackEvent } from '../../api/api.js';
import {
  streamShenlunGrade, streamShenlunGradeFree, uploadShenlunOcr, checkShenlunOutline, fetchShenlunPaperSummary,
} from '../../shenlun/shenlun-api.js';
import { buildShenlunUrl, buildShenlunFilterUrl, buildShenlunTabUrl, buildShenlunMatUrl } from '../../shenlun/shenlun-url.js';
import { toggleQFav as qfavToggle, missingSnapIds, mergeQFavSync } from '../../shenlun/shenlun-qfav.js';
import { qNavState } from '../../shenlun/shenlun-qnav.js';
import {
  countExamChars, resolveWordLimit, wordState, defaultTimerMinutes, fmtCountdown,
  splitMaterialSections, parseMaterialRefsFromQuestion, buildHighlightParts, missedPointsOf, diffSentences,
} from '../../shenlun/shenlun-words.js';
import { adoptServerDraft } from '../../shenlun/shenlun-draft.js';
import ShenlunGradePanel from '../../shenlun/shenlun-grade-panel.vue';
import { segResizeMixin } from '../../utils/seg-resize.js';
import { withBasePath } from '../../utils/hash-url.js';
import { toastOk, toastInfo, toastErr, toastErrFrom, humanErrorText, showUndoToast, dismissUndoToast } from '../../utils/toast.js';

const QTYPES = ['全部', '归纳概括', '综合分析', '提出对策', '贯彻执行', '大作文'];
const FREE_QTYPES = ['归纳概括', '综合分析', '提出对策', '贯彻执行', '大作文'];
const MTYPES = ['全部', '热点', '金句', '案例', '政策理论', '范文', '我的笔记'];
const TABS = [
  { label: '真题题库', value: 'q' },
  { label: '素材/范文', value: 'm' },
  { label: '作答记录', value: 'r' },
];

export default {
  components: { ShenlunGradePanel },
  mixins: [segResizeMixin],
  data() {
    return {
      QTYPES,
      FREE_QTYPES,
      MTYPES,
      tab: 'q',
      qtype: '全部',
      mtype: '全部',
      qs: [],
      mats: [],
      detail: null,
      showMat: true,
      showRef: false,
      expanded: 0,
      loading: false,
      qErr: '',
      mErr: '',
      rErr: '',
      myAnswer: '',
      ansFocus: false,
      draftSyncErr: false,
      grading: false,
      gradeThinkingSecs: 0,
      gradeError: '',
      gradePrecheck: null,
      gradeReport: null,
      gradeResult: '',
      lastAnswerId: 0,
      rewriteParentId: 0,
      rewriteMissedList: [],
      rewritePrevScore: null,
      showDiff: false,
      recMaterials: [],
      savedMatIds: [],
      savingMatId: 0,
      notesDirty: false,
      activeQuote: '',
      activeMatNo: 0,
      matScrollId: '',
      ocrLoading: false,
      ocrInfo: null,
      timerSecs: 1200,
      timerRunning: false,
      timerDirty: false,
      outlineOpen: false,
      outlineLoading: false,
      outlineForm: { title: '', thesis: '', sub1: '', sub2: '', sub3: '' },
      outlineRes: null,
      freeForm: { open: false, qtype: '归纳概括', maxScore: '', wordLimit: '', question: '', material: '', answer: '' },
      freeGrading: false,
      freePrecheck: null,
      freeThinkingSecs: 0,
      freeGradeError: '',
      freeInputCollapsed: false,
      freeReport: null,
      freeResult: '',
      paperSummary: null,
      history: [],
      showHist: false,
      recs: [],
      recLoading: false,
      pinMid: 0,
      hitMid: 0,
      hots: [],
      hotEnd: false,
      hOffset: 0,
      hotOthers: {},
      notes: [],
      noteForm: { open: false, id: 0, topic: '', title: '', content: '' },
      noteSaving: false,
      delNoteTarget: null,
      navDir: 'fade',
      favOnly: false,
      favIds: uni.getStorageSync('slMatFavIds') || [],
      favMats: uni.getStorageSync('slMatFavs') || [],
      favSynced: false,
      qOffset: 0,
      mOffset: 0,
      qEnd: false,
      mEnd: false,
      qTotal: 0,
      authed: !!getAuthUser(),
      qFavIds: uni.getStorageSync('slQFavIds') || [],
      qFavs: uni.getStorageSync('slQFavs') || [],
      qFavOnly: false,
      years: [],
      regions: [],
      year: 0,
      region: '',
      paper: '',
      fltOpen: false,
      splitH: 0,
    };
  },
  watch: {
    detail(v) {
      if (!v) this.abortGrading();
      // #ifdef H5
      if (typeof window !== 'undefined' && window.history) {
        window.history.replaceState(window.history.state, '', withBasePath(v && v.id ? buildShenlunUrl(v.id) : this.filterUrl()));
      }
      // #endif
      if (v) this.measureSplit();
      else this.splitH = 0;
    },
  },
  computed: {
    tabOpts() {
      return TABS.map((t) => t.label);
    },
    tabLabel() {
      return (TABS.find((t) => t.value === this.tab) || TABS[0]).label;
    },
    qtypeChips() {
      return QTYPES.map((t, i) => ({ label: t === '全部' ? '全部题型' : t, value: i }));
    },
    mtypeChips() {
      return MTYPES.map((t, i) => ({ label: t, value: i }));
    },
    yearChips() {
      return [{ label: '全部', value: 0 }].concat(this.years.map((y) => ({ label: String(y), value: y })));
    },
    shownMats() {
      return this.favOnly ? this.favMats : this.mats;
    },
    shownQs() {
      return this.qFavOnly ? this.qFavs : this.qs;
    },
    fltCount() {
      return (this.year ? 1 : 0) + (this.region ? 1 : 0);
    },
    qNav() {
      return qNavState(this.shownQs.map((q) => q && q.id), this.detail ? this.detail.id : 0);
    },
    answerChars() {
      return countExamChars(this.myAnswer);
    },
    freeAnswerChars() {
      return countExamChars(this.freeForm && this.freeForm.answer);
    },
    qWordLim() {
      return this.detail ? resolveWordLimit(this.detail.question, this.detail.rubric_meta) : null;
    },
    qWordSt() {
      return wordState(this.answerChars, this.qWordLim);
    },
    showSyncTip() {
      return !this.authed && (Boolean(this.gradeResult || this.gradeReport) || (this.myAnswer && this.myAnswer.trim().length >= 30));
    },
    freeQtypeChips() {
      return FREE_QTYPES.map((t, i) => ({ label: t, value: i }));
    },
    isDetailEssay() {
      return Boolean(this.detail && String(this.detail.qtype || '').includes('大作文'));
    },
    referencedMatNos() {
      const refs = this.detail && this.detail.rubric_meta && this.detail.rubric_meta.material_refs;
      if (Array.isArray(refs) && refs.length) return refs;
      return this.detail ? parseMaterialRefsFromQuestion(this.detail.question) : [];
    },
    materialSections() {
      return this.detail ? splitMaterialSections(this.detail.material) : [];
    },
    highlightedMaterialSections() {
      const secs = this.materialSections;
      if (!this.activeQuote) {
        return secs.map((sec) => ({ ...sec, parts: [{ text: sec.body, hit: false, firstHit: false }] }));
      }
      let matchedAny = false;
      let rawParts = secs.map((sec) => {
        if (this.activeMatNo && sec.no && this.activeMatNo !== sec.no) {
          return [{ text: sec.body, hit: false }];
        }
        const parts = buildHighlightParts(sec.body, this.activeQuote);
        if (parts.some((p) => p.hit)) matchedAny = true;
        return parts;
      });
      if (!matchedAny && this.activeMatNo) {
        rawParts = secs.map((sec) => buildHighlightParts(sec.body, this.activeQuote));
      }
      let hitAssigned = false;
      return secs.map((sec, idx) => ({
        ...sec,
        parts: rawParts[idx].map((p) => {
          let firstHit = false;
          if (p.hit && !hitAssigned) {
            hitAssigned = true;
            firstHit = true;
          }
          return { ...p, firstHit };
        }),
      }));
    },
    timerText() {
      return fmtCountdown(this.timerSecs);
    },
    rewriteMissed() {
      if (this.rewriteMissedList && this.rewriteMissedList.length) return this.rewriteMissedList;
      return missedPointsOf(this.gradeReport);
    },
    rewriteDiff() {
      if (!this.lastAnswerId || !this.history.length) return null;
      const cur = this.history.find((h) => h && h.id === this.lastAnswerId);
      if (!cur || cur.mode !== 'rewrite' || !cur.parent_id) return null;
      const parent = this.history.find((h) => h && h.id === cur.parent_id);
      if (!parent) return null;
      const rows = diffSentences(parent.answer || '', cur.answer || '');
      return {
        parentScore: parent.score,
        curScore: cur.score,
        delta: this.recordScoreDelta(cur, this.history),
        added: rows.filter((r) => r.type === 'add').length,
        removed: rows.filter((r) => r.type === 'del').length,
        rows,
      };
    },
    matchedLastHist() {
      if (!this.detail || !this.history.length || this.grading || this.gradeReport || this.gradeResult || this.rewriteParentId) {
        return null;
      }
      const latest = this.history[0];
      if (!latest || !latest.answer) return null;
      const cur = (this.myAnswer || '').trim();
      if (!cur || cur !== String(latest.answer || '').trim()) return null;
      return latest;
    },
  },
  onShow() {
    this.authed = !!getAuthUser();
    // #ifdef H5
    if (typeof window !== 'undefined') {
      if (!this._slKeyHandler) {
        this._slKeyHandler = (e) => this.onSlKeydown(e);
        window.addEventListener('keydown', this._slKeyHandler);
      }
      if (!this._slHashHandler) {
        this._slHashHandler = () => this.onSlHashChange();
        window.addEventListener('hashchange', this._slHashHandler);
      }
    }
    // #endif
  },
  onHide() {
    this.flushDraft();
    // #ifdef H5
    if (typeof window !== 'undefined') {
      if (this._slKeyHandler) {
        window.removeEventListener('keydown', this._slKeyHandler);
        this._slKeyHandler = null;
      }
      if (this._slHashHandler) {
        window.removeEventListener('hashchange', this._slHashHandler);
        this._slHashHandler = null;
      }
    }
    // #endif
  },
  onUnload() {
    this._unmounted = true;
    this.abortGrading();
    this.abortFreeGrading();
    this.stopTimer();
    if (this._locateTimer) {
      clearTimeout(this._locateTimer);
      this._locateTimer = null;
    }
    dismissUndoToast(true);
    this.flushDraft();
    // #ifdef H5
    if (typeof window !== 'undefined') {
      if (this._slKeyHandler) {
        window.removeEventListener('keydown', this._slKeyHandler);
        this._slKeyHandler = null;
      }
      if (this._slHashHandler) {
        window.removeEventListener('hashchange', this._slHashHandler);
        this._slHashHandler = null;
      }
    }
    // #endif
  },
  onResize() {
    if (this.detail) this.measureSplit();
  },
  onLoad(opts) {
    this.restoreFreeDraft();
    const tab = (opts && opts.tab) || 'q';
    if (opts && typeof opts.paper === 'string' && opts.paper && opts.paper.length <= 100) this.paper = opts.paper;
    if (this.paper && tab === 'q') this.loadPaperSummary();
    this.loadFilters().then(() => {
      if (!opts || tab !== 'q' || this.qFavOnly || !(opts.year || opts.region)) return;
      const y = Number(opts.year || '');
      if (Number.isInteger(y) && y >= 2000 && y <= 2100 && (!this.years.length || this.years.includes(y))) {
        this.year = y;
      }
      const rg = typeof opts.region === 'string' ? opts.region.trim() : '';
      if (rg && rg.length <= 40 && (!this.regions.length || this.regions.includes(rg))) {
        this.region = rg;
      }
      this.qOffset = 0;
      this.qEnd = false;
      this.syncFilterUrl();
      this.loadQs();
    });
    if (tab === 'r') this.switchRec();
    else if (tab === 'm') {
      if (MTYPES.includes(opts.mtype || '')) this.mtype = opts.mtype;
      if (/^\d+$/.test(opts.mid || '')) this.pinMid = Number(opts.mid);
      else if (opts.fav === '1') this.favOnly = true;
      this.switchMat();
    } else {
      if (opts && QTYPES.includes(opts.qtype || '')) this.qtype = opts.qtype;
      if (opts && opts.fav === '1') this.enterQFavView();
      else if (!(opts && (opts.year || opts.region))) this.loadQs();
    }
    if (opts && /^\d+$/.test(opts.id || '')) this.openQ(Number(opts.id));
    this.syncQFavs();
  },
  methods: {
    async loadQs(append) {
      const seq = (this._qSeq = (this._qSeq || 0) + 1);
      this.loading = !append;
      this.qErr = '';
      try {
        const t = this.qtype === '全部' ? '' : '&qtype=' + encodeURIComponent(this.qtype);
        const y = this.year ? '&year=' + this.year : '';
        const rg = this.region ? '&region=' + encodeURIComponent(this.region) : '';
        const pp = this.paper ? '&paper=' + encodeURIComponent(this.paper) : '';
        const d = await request('/api/shenlun/questions?limit=20&offset=' + this.qOffset + t + y + rg + pp);
        if (seq !== this._qSeq) return;
        const items = d.items || [];
        this.qEnd = items.length < 20;
        this.qTotal = d.total || items.length;
        this.qs = append ? this.qs.concat(items) : items;
      } catch (e) {
        if (seq !== this._qSeq) return;
        this.qErr = e.message || '网络异常';
        uni.showToast({ title: '加载失败：' + e.message, icon: 'none' });
      }
      if (seq === this._qSeq) this.loading = false;
    },
    async loadMats(append) {
      if (this.mtype === '热点') return this.loadHots(append);
      if (this.mtype === '我的笔记') return this.loadNotes();
      this.loading = !append;
      this.mErr = '';
      try {
        const t = this.mtype === '全部' ? '' : '&type=' + encodeURIComponent(this.mtype);
        const d = await request('/api/shenlun/materials?limit=20&offset=' + this.mOffset + t);
        const items = d.items || [];
        this.mEnd = items.length < 20;
        this.mats = append ? this.mats.concat(items) : items;
        if (!append && this.pinMid) {
          const midv = this.pinMid;
          this.pinMid = 0;
          let hit = this.mats.find((m) => m.id === midv);
          if (!hit) {
            try {
              const r = await request('/api/shenlun/materials?id=' + midv);
              hit = (r.items || [])[0];
            } catch (e2) {
              /* 深链命中拉取失败不阻断列表 */
            }
          }
          if (hit) {
            this.mats = [hit].concat(this.mats.filter((m) => m.id !== midv));
            this.hitMid = midv;
            this.expanded = midv;
          }
        }
      } catch (e) {
        this.mErr = e.message || '网络异常';
        uni.showToast({ title: '加载失败：' + e.message, icon: 'none' });
      }
      this.loading = false;
    },
    async loadFilters() {
      try {
        const d = await request('/api/shenlun/filters');
        this.years = d.years || [];
        this.regions = d.regions || [];
      } catch (e) {
        /* 筛选项加载失败不阻断列表 */
      }
    },
    setYear(y) {
      this.qFavOnly = false;
      this.year = y;
      this.qOffset = 0;
      this.qEnd = false;
      this.detail = null;
      this.syncFilterUrl();
      this.loadQs();
    },
    clearPaper() {
      this.applyPaper('');
    },
    applyPaper(p) {
      const next = typeof p === 'string' && p.length <= 100 ? p : '';
      if (next === this.paper) return;
      this.qFavOnly = false;
      this.paper = next;
      if (next) {
        this.qtype = '全部';
        this.year = 0;
        this.region = '';
      }
      this.qOffset = 0;
      this.qEnd = false;
      this.syncFilterUrl();
      this.loadQs();
      this.loadPaperSummary();
    },
    async loadPaperSummary() {
      if (!this.paper) {
        this.paperSummary = null;
        return;
      }
      try {
        this.paperSummary = await fetchShenlunPaperSummary(this.paper);
      } catch (e) {
        this.paperSummary = null;
      }
    },
    filterUrl() {
      if (this.tab !== 'q') return buildShenlunTabUrl(this.tab, this.mtype, this.favOnly);
      return buildShenlunFilterUrl({ paper: this.paper, qtype: this.qtype, year: this.year, region: this.region, fav: this.qFavOnly });
    },
    syncFilterUrl() {
      // #ifdef H5
      if (!this._unmounted && typeof window !== 'undefined' && window.history && !this.detail) {
        window.history.replaceState(window.history.state, '', withBasePath(this.filterUrl()));
      }
      // #endif
    },
    onTabChange(opt) {
      const label = opt && typeof opt === 'object' ? opt.value : opt;
      const t = TABS.find((x) => x.label === label);
      if (!t || t.value === this.tab) return;
      this.abortGrading();
      if (t.value === 'q') this.tapQ();
      else if (t.value === 'm') this.tapMat();
      else this.tapRec();
    },
    onRegionChange({ value }) {
      this.setRegion(value || '');
    },
    tapQ() {
      this.tab = 'q';
      this.syncFilterUrl();
    },
    tapMat() {
      this.abortGrading();
      this.detail = null;
      this.switchMat();
      this.syncFilterUrl();
    },
    tapRec() {
      this.abortGrading();
      this.detail = null;
      this.switchRec();
      this.syncFilterUrl();
    },
    clearFlt() {
      this.qFavOnly = false;
      this.qtype = '全部';
      this.year = 0;
      this.region = '';
      this.paper = '';
      this.paperSummary = null;
      this.syncFilterUrl();
      this.qOffset = 0;
      this.qEnd = false;
      this.loadQs();
    },
    setRegion(r) {
      this.qFavOnly = false;
      this.region = r;
      this.qOffset = 0;
      this.qEnd = false;
      this.detail = null;
      this.syncFilterUrl();
      this.loadQs();
    },
    switchMat() {
      this.tab = 'm';
      if (this.mtype === '我的笔记' && this.notesDirty) {
        this.notesDirty = false;
        this.loadNotes();
      } else {
        const empty = this.mtype === '热点' ? !this.hots.length : this.mtype === '我的笔记' ? !this.notes.length : !this.mats.length;
        if (empty) this.loadMats();
      }
      if (!this.favSynced) {
        this.favSynced = true;
        this.syncFavs();
      }
    },
    loadRecs() {
      return this.switchRec();
    },
    async switchRec() {
      this.tab = 'r';
      const uid = anonUid();
      if (!uid) {
        this.recs = [];
        return;
      }
      this.rErr = '';
      const p = '/api/shenlun/history?limit=50&uid=' + encodeURIComponent(uid);

      // 快照即显：uid API 长尾下先用最近成功快照铺屏，真实响应到达后覆盖
      const snap = snapPeek(p);
      if (snap) this.recs = snap.items || [];
      this.recLoading = !snap;

      try {
        const d = await request(p);
        this.recs = d.items || [];
      } catch (e) {
        this.rErr = e.message || '网络异常';
        uni.showToast({ title: '加载失败：' + e.message, icon: 'none' });
      }
      this.recLoading = false;
    },
    setQtype(t) {
      this.qFavOnly = false;
      this.qtype = t;
      this.qOffset = 0;
      this.qEnd = false;
      this.detail = null;
      this.syncFilterUrl();
      this.loadQs();
    },
    qMeta(text) {
      const s = String(text || '');
      const score = (s.match(/(\d+)\s*分/) || [])[1];
      const wm = s.match(/(?:不超过|不多于)\s*(\d+)\s*字|(\d+)\s*字以内/);
      const words = wm && (wm[1] || wm[2]);
      const parts = [];
      if (score) parts.push(score + ' 分');
      if (words) parts.push('≤' + words + ' 字');
      return parts.join(' · ');
    },
    toggleQFav(q) {
      const r = qfavToggle({ ids: this.qFavIds, snaps: this.qFavs }, q);
      this.qFavIds = r.ids;
      this.qFavs = r.snaps;
      uni.setStorageSync('slQFavIds', this.qFavIds);
      uni.setStorageSync('slQFavs', this.qFavs);
      const uid = anonUid();
      if (uid) request('/api/shenlun/qfavs', { method: 'POST', data: { uid, qid: q.id, on: r.added } }).catch(() => {});
      if (!r.added) showUndoToast({ text: '已取消收藏题目', onUndo: () => { if (!this.qFavIds.includes(Number(q && q.id))) this.toggleQFav(q); } });
      else {
        dismissUndoToast(false);
        toastOk('已收藏题目');
      }
    },
    async syncQFavs() {
      const uid = anonUid();
      if (!uid) return;
      try {
        const d = await request('/api/shenlun/qfavs?uid=' + encodeURIComponent(uid));
        const r = mergeQFavSync({ ids: this.qFavIds, snaps: this.qFavs }, d);
        for (const id of r.pushIds) {
          request('/api/shenlun/qfavs', { method: 'POST', data: { uid, qid: id, on: true } }).catch(() => {});
        }
        this.qFavIds = r.ids;
        this.qFavs = r.snaps;
        uni.setStorageSync('slQFavIds', this.qFavIds);
        uni.setStorageSync('slQFavs', this.qFavs);
      } catch (e) { /* 非关键路径 */ }
    },
    toggleQFavOnly() {
      if (this.qFavOnly) this.qFavOnly = false;
      else this.enterQFavView();
      this.syncFilterUrl();
    },
    enterQFavView() {
      this.qFavOnly = true;
      this.detail = null;
      for (const id of missingSnapIds(this.qFavIds, this.qFavs).slice(0, 20)) {
        request('/api/shenlun/questions/' + id)
          .then((d) => {
            const it = d && d.item;
            if (it && !this.qFavs.some((x) => x && x.id === it.id)) {
              this.qFavs = this.qFavs.concat([{ id: it.id, qtype: it.qtype, paper: it.paper, exam_year: it.exam_year, exam_region: it.exam_region, question: it.question }]);
              uni.setStorageSync('slQFavs', this.qFavs);
            }
          })
          .catch(() => {});
      }
    },
    toggleFav(m) {
      const i = this.favIds.indexOf(m.id);
      const on = i < 0;
      if (on) {
        this.favIds.push(m.id);
        this.favMats.unshift(m);
      } else {
        this.favIds.splice(i, 1);
        this.favMats = this.favMats.filter((x) => x.id !== m.id);
      }
      uni.setStorageSync('slMatFavIds', this.favIds);
      uni.setStorageSync('slMatFavs', this.favMats);
      const uid = anonUid();
      if (uid) request('/api/shenlun/mat_favs', { method: 'POST', data: { uid, mid: m.id, on } }).catch(() => {});
      if (!on) showUndoToast({ text: '已取消收藏素材', onUndo: () => { if (!this.favIds.includes(m.id)) this.toggleFav(m); } });
      else {
        dismissUndoToast(false);
        toastOk('已收藏素材');
      }
    },
    async syncFavs() {
      const uid = anonUid();
      if (!uid) return;
      try {
        const d = await request('/api/shenlun/mat_favs?uid=' + encodeURIComponent(uid));
        const serverIds = d.ids || [];
        const localOnly = this.favIds.filter((id) => !serverIds.includes(id));
        for (const id of localOnly) {
          request('/api/shenlun/mat_favs', { method: 'POST', data: { uid, mid: id, on: true } }).catch(() => {});
        }
        const merged = (d.items || []).filter((x) => !localOnly.includes(x.id));
        this.favMats = [...this.favMats.filter((x) => localOnly.includes(x.id)), ...merged];
        this.favIds = this.favMats.map((x) => x.id);
        uni.setStorageSync('slMatFavIds', this.favIds);
        uni.setStorageSync('slMatFavs', this.favMats);
      } catch (e) { /* 非关键路径 */ }
    },
    toggleFavOnly() {
      this.favOnly = !this.favOnly;
      this.syncFilterUrl();
    },
    setMtype(t) {
      this.favOnly = false;
      this.mtype = t;
      this.mOffset = 0;
      this.mEnd = false;
      this.hOffset = 0;
      this.hotEnd = false;
      this.syncFilterUrl();
      this.loadMats();
    },
    loadMore() {
      this.qOffset += 20;
      this.loadQs(true);
    },
    loadMoreMat() {
      if (this.mtype === '热点') {
        this.hOffset += 20;
        this.loadHots(true);
        return;
      }
      if (this.mtype === '我的笔记') return;
      this.mOffset += 20;
      this.loadMats(true);
    },
    // ---------- 热点三段式 ----------
    hotSegRows(g) {
      return ['内涵', '角度', '金句'].map((name) => ({ name, items: (g.segs && g.segs[name]) || [] })).filter((r) => r.items.length);
    },
    async loadHots(append) {
      this.loading = !append;
      this.mErr = '';
      try {
        const d = await request('/api/shenlun/hotspots?limit=20&offset=' + this.hOffset);
        const items = d.items || [];
        this.hotEnd = items.length < 20;
        this.hots = append ? this.hots.concat(items) : items;
      } catch (e) {
        this.mErr = e.message || '网络异常';
        uni.showToast({ title: '加载失败：' + e.message, icon: 'none' });
      }
      this.loading = false;
    },
    // ---------- 我的笔记 ----------
    async loadNotes() {
      this.loading = true;
      this.mErr = '';
      this.notesDirty = false;
      try {
        const uid = anonUid();
        const d = await request('/api/shenlun/notes?uid=' + encodeURIComponent(uid));
        this.notes = d.items || [];
      } catch (e) {
        this.mErr = e.message || '网络异常';
        uni.showToast({ title: '加载失败：' + e.message, icon: 'none' });
      }
      this.loading = false;
    },
    openNoteForm(n) {
      this.noteForm = n
        ? { open: true, id: n.id, topic: n.topic || '', title: n.title || '', content: n.content }
        : { open: true, id: 0, topic: '', title: '', content: '' };
    },
    async saveNote() {
      const f = this.noteForm;
      if (this.noteSaving) return;
      if (!f.content.trim()) {
        toastInfo('请填写笔记内容');
        return;
      }
      this.noteSaving = true;
      try {
        const uid = anonUid();
        await request('/api/shenlun/notes', {
          method: 'POST',
          data: { uid, id: f.id || undefined, topic: f.topic, title: f.title, content: f.content },
        });
        this.noteForm.open = false;
        this.loadNotes();
        toastOk('笔记已保存');
      } catch (e) {
        toastErrFrom(e, '保存失败，请稍后重试');
      } finally {
        this.noteSaving = false;
      }
    },
    delNote(n) {
      this.delNoteTarget = n;
    },
    async confirmDelNote() {
      const n = this.delNoteTarget;
      this.delNoteTarget = null;
      if (!n) return;
      try {
        const uid = anonUid();
        await request('/api/shenlun/notes/delete', { method: 'POST', data: { uid, id: n.id } });
        this.loadNotes();
        toastOk('笔记已删除');
      } catch (e) {
        toastErrFrom(e, '删除失败，请稍后重试');
      }
    },
    // #ifdef H5
    onSlKeydown(e) {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      const tag = (e.target && e.target.tagName) || '';
      if (/INPUT|TEXTAREA|SELECT/.test(tag) || (e.target && e.target.isContentEditable)) return;
      if (this.delNoteTarget) {
        if (e.key === 'Escape') this.delNoteTarget = null;
        return;
      }
      if (this.tab !== 'q' || !this.detail) return;
      if (e.key === 'ArrowLeft' && this.qNav.prevId) { e.preventDefault(); this.openQ(this.qNav.prevId, 'prev'); }
      else if (e.key === 'ArrowRight' && this.qNav.nextId) { e.preventDefault(); this.openQ(this.qNav.nextId, 'next'); }
    },
    onSlHashChange() {
      if (this._unmounted || typeof window === 'undefined') return;
      const hash = String(window.location.hash || '');
      if (!hash.includes('/pkgA/shenlun/shenlun')) return;
      const qIdx = hash.indexOf('?');
      if (qIdx < 0) return;
      const params = new URLSearchParams(hash.slice(qIdx + 1));
      const idRaw = params.get('id') || '';
      if (/^\d+$/.test(idRaw)) {
        const newId = Number(idRaw);
        if (newId > 0 && (!this.detail || this.detail.id !== newId)) {
          this.tab = 'q';
          this.openQ(newId);
        }
      }
    },
    // #endif
    // ≥768 双栏独立滚动：量出分栏顶部到视口底的高度，交给两列 scroll-view
    measureSplit() {
      const win = (uni.getSystemInfoSync && uni.getSystemInfoSync()) || {};
      if ((win.windowWidth || 0) < 768) {
        this.splitH = 0;
        return;
      }
      this.$nextTick(() => {
        uni.createSelectorQuery()
          .in(this)
          .select('.d-cols')
          .boundingClientRect((r) => {
            const top = r && r.top != null ? r.top : 0;
            const vh = (typeof window !== 'undefined' && window.innerHeight) || win.windowHeight || 700;
            const safeTop = top > 0 ? top : 96;
            this.splitH = Math.max(360, Math.floor(vh - safeTop - 16));
          })
          .exec();
      });
    },
    async openQ(id, dir = 'fade') {
      this.abortGrading();
      if (this.detail && this.detail.id && this.detail.id !== id) this.flushDraft();
      const seq = (this._openSeq = (this._openSeq || 0) + 1);
      try {
        const d = await request('/api/shenlun/questions/' + id);
        if (seq !== this._openSeq || this._unmounted) return;
        this.navDir = dir;
        this.detail = d.item;
        this.showMat = true;
        this.showRef = false;
        this.myAnswer = uni.getStorageSync('slDraft:' + id) || '';
        this.draftSyncErr = false;
        this.syncDraft(id);
        this.gradePrecheck = null;
        this.gradeReport = null;
        this.gradeResult = '';
        this.gradeError = '';
        this.lastAnswerId = 0;
        this.recMaterials = [];
        this.showDiff = false;
        this.activeQuote = '';
        this.activeMatNo = 0;
        this.matScrollId = '';
        this.ocrInfo = null;
        // 恢复本题持久化立意提纲
        const savedOl = uni.getStorageSync('slOutline:' + id);
        if (savedOl && typeof savedOl === 'object') {
          const f = savedOl.form || {};
          this.outlineForm = {
            title: f.title || '',
            thesis: f.thesis || '',
            sub1: f.sub1 || '',
            sub2: f.sub2 || '',
            sub3: f.sub3 || '',
          };
          this.outlineRes = savedOl.res || null;
          this.outlineOpen = Boolean(savedOl.open);
        } else {
          this.outlineOpen = false;
          this.outlineRes = null;
          this.outlineForm = { title: '', thesis: '', sub1: '', sub2: '', sub3: '' };
        }
        // 恢复本题持久化二改上下文
        const savedRw = uni.getStorageSync('slRewrite:' + id);
        if (savedRw && typeof savedRw === 'object' && savedRw.parentId) {
          this.rewriteParentId = Number(savedRw.parentId) || 0;
          this.rewriteMissedList = Array.isArray(savedRw.missed) ? savedRw.missed : [];
          this.rewritePrevScore = savedRw.prevScore !== undefined ? savedRw.prevScore : null;
        } else {
          this.rewriteParentId = 0;
          this.rewriteMissedList = [];
          this.rewritePrevScore = null;
        }
        this.resetTimer();
        this.history = [];
        this.showHist = false;
        this.loadHistory(id);
        uni.pageScrollTo({ scrollTop: 0, duration: 0 });
      } catch (e) {
        if (seq !== this._openSeq) return;
        toastErrFrom(e, '题目加载失败，请稍后重试');
      }
    },
    // 作答记录直达：还原「材料 + 当次作答 + 批改结果」的完整作答界面（若有未交草稿，还原后支持 4.5s 撤销）
    async openRec(r) {
      if (!r || !r.qid) return;
      const curDraft = (this.detail && this.detail.id === r.qid ? this.myAnswer : uni.getStorageSync('slDraft:' + r.qid)) || '';
      this.tab = 'q';
      await this.openQ(r.qid);
      if (!this.detail || this.detail.id !== r.qid) return;
      const prevRes = this.gradeResult;
      const prevRep = this.gradeReport;
      if (r.answer) {
        this.myAnswer = r.answer;
        uni.setStorageSync('slDraft:' + r.qid, r.answer);
      }
      this.gradeError = '';
      this.gradeResult = r.result || '';
      this.gradeReport = r.report || null;
      this.lastAnswerId = r.id || 0;
      this.showDiff = false;
      this.recMaterials = (r.report && r.report.recommended_materials) || [];
      if (curDraft && curDraft !== r.answer) {
        const qid = r.qid;
        showUndoToast({
          text: '已还原历史作答，原草稿可撤销恢复',
          onUndo: () => {
            uni.setStorageSync('slDraft:' + qid, curDraft);
            if (this.detail && this.detail.id === qid) {
              this.myAnswer = curDraft;
              this.gradeResult = prevRes;
              this.gradeReport = prevRep;
            }
            toastOk('已恢复原草稿');
          },
        });
      } else {
        toastOk('已还原本次作答与批改结果');
      }
    },
    // 同题历史作答：点条目即换回那次作答与批改（若有不同草稿，提供 4.5s 撤销恢复）
    async applyHist(h) {
      if (!h || !this.detail) return;
      const target = h.answer || '';
      const prevDraft = this.myAnswer || '';
      const prevRes = this.gradeResult;
      const prevRep = this.gradeReport;
      const qid = this.detail.id;
      if (target) {
        this.myAnswer = target;
        uni.setStorageSync('slDraft:' + qid, target);
      }
      this.gradeError = '';
      this.gradeResult = h.result || '';
      this.gradeReport = h.report || null;
      this.lastAnswerId = h.id || 0;
      this.showDiff = false;
      this.recMaterials = (h.report && h.report.recommended_materials) || [];
      this.exitRewrite();
      if (prevDraft && prevDraft !== target) {
        showUndoToast({
          text: '已还原历史作答，原草稿可撤销恢复',
          onUndo: () => {
            uni.setStorageSync('slDraft:' + qid, prevDraft);
            if (this.detail && this.detail.id === qid) {
              this.myAnswer = prevDraft;
              this.gradeResult = prevRes;
              this.gradeReport = prevRep;
            }
            toastOk('已恢复原草稿');
          },
        });
      } else {
        toastOk('已还原这次作答与批改');
      }
    },
    viewLastGraded(h) {
      if (!h) return;
      this.gradeError = '';
      this.gradeResult = h.result || '';
      this.gradeReport = h.report || null;
      this.lastAnswerId = h.id || 0;
      this.showDiff = false;
      this.recMaterials = (h.report && h.report.recommended_materials) || [];
      toastOk('已展开上次批改报告');
    },
    startRewriteFromLast(h) {
      if (!h) return;
      this.gradeError = '';
      this.gradeResult = h.result || '';
      this.gradeReport = h.report || null;
      this.lastAnswerId = h.id || 0;
      this.recMaterials = (h.report && h.report.recommended_materials) || [];
      this.startRewrite(h);
    },
    recordScoreDelta(item, list) {
      if (!item) return null;
      if (item.score_delta !== null && item.score_delta !== undefined) return Number(item.score_delta);
      if (item.report && item.report.score_delta !== null && item.report.score_delta !== undefined) {
        return Number(item.report.score_delta);
      }
      if (item.parent_id && item.score !== null && item.score !== undefined && Array.isArray(list)) {
        const parent = list.find((x) => x && x.id === item.parent_id);
        if (parent && parent.score !== null && parent.score !== undefined) {
          return Math.round((Number(item.score) - Number(parent.score)) * 10) / 10;
        }
      }
      return null;
    },
    fmtDelta(d) {
      const n = Number(d);
      if (!Number.isFinite(n)) return '';
      const s = Number.isInteger(n) ? String(n) : n.toFixed(1);
      return (n >= 0 ? '+' : '') + s + '分';
    },
    copyQLink() {
      if (!this.detail) return;
      const url = (typeof window !== 'undefined' ? window.location.origin : '') + buildShenlunUrl(this.detail.id);
      uni.setClipboardData({ data: url, success: () => toastOk('链接已复制，发给考友直达本题') });
    },
    copyMatLink(m) {
      const url = (typeof window !== 'undefined' ? window.location.origin : '') + buildShenlunMatUrl(m.id, m.type);
      uni.setClipboardData({ data: url, success: () => toastOk('链接已复制，发给考友直达本条素材') });
    },
    flushDraft() {
      if (this._draftTimer) {
        clearTimeout(this._draftTimer);
        this._draftTimer = null;
        if (this.detail && this.detail.id) this.pushDraft(this.detail.id);
      }
    },
    saveDraft() {
      if (!this.detail) return;
      const k = 'slDraft:' + this.detail.id;
      if (this.myAnswer) uni.setStorageSync(k, this.myAnswer);
      else uni.removeStorageSync(k);
      const qid = this.detail.id;
      clearTimeout(this._draftTimer);
      this._draftTimer = setTimeout(() => this.pushDraft(qid), 1500);
    },
    pushDraft(qid, content) {
      const uid = anonUid();
      if (!uid) return;
      const c = content !== undefined ? content : (this.detail && this.detail.id === qid ? this.myAnswer : uni.getStorageSync('slDraft:' + qid) || '');
      request('/api/shenlun/draft', { method: 'POST', data: { uid, qid, content: c } })
        .then(() => {
          if (!this._unmounted && this.detail && this.detail.id === qid) this.draftSyncErr = false;
        })
        .catch(() => {
          if (!this._unmounted && this.detail && this.detail.id === qid) this.draftSyncErr = true;
        });
    },
    async syncDraft(id) {
      const uid = anonUid();
      if (!uid) return;
      try {
        const d = await request('/api/shenlun/draft?uid=' + encodeURIComponent(uid) + '&qid=' + id);
        if (!this.detail || this.detail.id !== id) return;
        const adopted = adoptServerDraft(this.myAnswer, d);
        if (adopted !== null) {
          this.myAnswer = adopted;
          uni.setStorageSync('slDraft:' + id, adopted);
        }
      } catch (e) { /* 非关键路径 */ }
    },
    async loadHistory(id) {
      const uid = anonUid();
      if (!uid) return;
      try {
        const d = await request('/api/shenlun/history?qid=' + id + '&uid=' + encodeURIComponent(uid));
        if (this.detail && this.detail.id === id) {
          this.history = d.items || [];
          const latest = this.history[0];
          if (
            latest &&
            latest.answer &&
            !this.lastAnswerId &&
            !this.gradeReport &&
            !this.gradeResult &&
            (this.myAnswer || '').trim() === String(latest.answer).trim()
          ) {
            this.lastAnswerId = latest.id || 0;
          }
        }
      } catch (e) {
        /* 历史加载失败不阻断 */
      }
    },
    fmtTime(ts) {
      return fmtYMDHM(ts);
    },
    goSyncLogin() {
      trackEvent('login_nudge_click', 'shenlun_sync');
      uni.navigateTo({ url: '/pkgA/user/login' });
    },
    goBrowseMaterials() {
      this.freeForm.open = false;
      this.tapMat();
    },
    async ensureAccessForAi() {
      if (hasAccessCode()) return true;
      const info = await fetchAccessInfo();
      if (info && info.required) {
        const ok = await promptAccessCode();
        if (!ok) {
          if (this.detail && (this.myAnswer || '').trim()) {
            uni.showToast({ title: '已取消，作答内容已保留为草稿', icon: 'none' });
            this.saveDraft();
          } else {
            toastInfo('已取消');
          }
          return false;
        }
      }
      return true;
    },
    isReferencedMat(no) {
      return no > 0 && this.referencedMatNos.includes(no);
    },
    onLocateQuote({ quote, materialNo }) {
      const wasCollapsed = !this.showMat;
      this.showMat = true;
      this.activeQuote = quote || '';
      this.activeMatNo = Number(materialNo) || 0;
      this.matScrollId = '';
      if (this._locateTimer) {
        clearTimeout(this._locateTimer);
        this._locateTimer = null;
      }
      const doScroll = () => {
        this._locateTimer = null;
        if (this._unmounted || !this.detail) return;
        const hasHit = this.highlightedMaterialSections.some((sec) => sec.parts.some((p) => p.firstHit));
        const targetId = hasHit ? 'mat-hl-hit' : (this.activeMatNo > 0 ? 'mat-sec-' + this.activeMatNo : '');
        if (targetId) this.matScrollId = targetId;
        // #ifdef H5
        if (typeof document !== 'undefined') {
          const el =
            (targetId && document.getElementById(targetId)) ||
            (this.activeMatNo > 0 && document.getElementById('mat-sec-' + this.activeMatNo)) ||
            document.querySelector('.d-col-l');
          if (el && typeof el.scrollIntoView === 'function') {
            const block = el.classList && el.classList.contains('d-col-l') ? 'start' : 'center';
            el.scrollIntoView({ behavior: 'smooth', block });
          }
        }
        // #endif
      };
      this.$nextTick(() => {
        if (wasCollapsed) this._locateTimer = setTimeout(doScroll, 260);
        else doScroll();
      });
      toastInfo(this.activeMatNo ? `已定位至给定资料 ${this.activeMatNo}` : '已标黄原文依据');
    },
    onFreeLocateQuote() {
      if (this.freeForm.material && this.freeForm.material.trim()) {
        this.freeInputCollapsed = false;
        toastInfo('自由题原文在上方材料区');
      } else {
        toastInfo('未粘贴给定资料，自由题原文可在上方材料区补充');
      }
    },
    clearQuoteHighlight() {
      this.activeQuote = '';
      this.activeMatNo = 0;
      this.matScrollId = '';
    },
    // ---------- 考场倒计时 ----------
    resetTimer() {
      this.stopTimer();
      this.timerSecs = defaultTimerMinutes(this.detail && this.detail.qtype) * 60;
      this.timerDirty = false;
    },
    stopTimer() {
      if (this._timerHandle) {
        clearInterval(this._timerHandle);
        this._timerHandle = null;
      }
      this.timerRunning = false;
    },
    toggleTimer() {
      if (this.timerRunning) {
        this.stopTimer();
        return;
      }
      if (this.timerSecs <= 0) this.resetTimer();
      this.timerRunning = true;
      this.timerDirty = true;
      this._timerHandle = setInterval(() => {
        if (this.timerSecs > 0) this.timerSecs -= 1;
        else {
          this.stopTimer();
          toastInfo('参考作答时间到，可以收尾提交批改');
        }
      }, 1000);
    },
    // ---------- 拍照识别手写稿（H5 端侧 Canvas 压缩 + 3500 字截断 + 撤销保护） ----------
    // #ifdef H5
    compressOcrImageH5(src) {
      return new Promise((resolve) => {
        if (!src || typeof document === 'undefined' || typeof Image === 'undefined') {
          resolve(src);
          return;
        }
        const isFile = typeof File !== 'undefined' && src instanceof File;
        const url = isFile && typeof URL !== 'undefined' ? URL.createObjectURL(src) : (typeof src === 'string' ? src : '');
        if (!url) {
          resolve(src);
          return;
        }
        const revoke = () => {
          if (isFile && typeof URL !== 'undefined') {
            try { URL.revokeObjectURL(url); } catch (e) { /* ignore */ }
          }
        };
        const img = new Image();
        img.onload = () => {
          try {
            const w0 = img.naturalWidth || img.width || 0;
            const h0 = img.naturalHeight || img.height || 0;
            if (!w0 || !h0) {
              revoke();
              resolve(src);
              return;
            }
            const maxSide = 1600;
            let w = w0;
            let h = h0;
            if (w0 > maxSide || h0 > maxSide) {
              if (w0 >= h0) {
                w = maxSide;
                h = Math.max(1, Math.round((h0 * maxSide) / w0));
              } else {
                h = maxSide;
                w = Math.max(1, Math.round((w0 * maxSide) / h0));
              }
            }
            const canvas = document.createElement('canvas');
            canvas.width = w;
            canvas.height = h;
            const ctx = canvas.getContext('2d');
            if (!ctx) {
              revoke();
              resolve(src);
              return;
            }
            ctx.fillStyle = '#ffffff';
            ctx.fillRect(0, 0, w, h);
            ctx.drawImage(img, 0, 0, w, h);
            canvas.toBlob(
              (blob) => {
                revoke();
                if (blob && blob.size > 0 && (!isFile || blob.size < src.size || w !== w0 || h !== h0 || src.size > 4 * 1024 * 1024)) {
                  const base = isFile ? String(src.name || 'handwriting').replace(/\.[^.]+$/, '') : 'handwriting';
                  resolve(typeof File !== 'undefined' ? new File([blob], base + '.jpg', { type: 'image/jpeg' }) : blob);
                } else {
                  resolve(src);
                }
              },
              'image/jpeg',
              0.82,
            );
          } catch (e) {
            revoke();
            resolve(src);
          }
        };
        img.onerror = () => {
          revoke();
          resolve(src);
        };
        img.src = url;
      });
    },
    // #endif
    async pickOcrPhoto() {
      if (this.ocrLoading) return;
      if (!(await this.ensureAccessForAi())) return;
      uni.chooseImage({
        count: 4,
        sizeType: ['compressed'],
        success: async (res) => {
          const rawFiles = (res.tempFiles || []).slice(0, 4);
          const paths = (res.tempFilePaths || []).slice(0, 4);
          if (!rawFiles.length && !paths.length) return;
          const qid = this.detail && this.detail.id;
          this.ocrLoading = true;
          this.ocrInfo = null;
          try {
            let uploadFiles = rawFiles.filter((f) => typeof File !== 'undefined' && f instanceof File);
            // #ifdef H5
            const sources = uploadFiles.length ? uploadFiles : paths;
            if (sources.length) {
              const compressed = await Promise.all(sources.map((s) => this.compressOcrImageH5(s)));
              const validFiles = compressed.filter((f) => typeof File !== 'undefined' && (f instanceof File || (typeof Blob !== 'undefined' && f instanceof Blob)));
              if (validFiles.length) uploadFiles = validFiles;
            }
            // #endif
            const d = await uploadShenlunOcr({
              files: uploadFiles,
              filePaths: paths,
            });
            if (this._unmounted || (qid && (!this.detail || this.detail.id !== qid))) return;
            if (d && d.text) {
              const prevDraft = this.myAnswer || '';
              const combined = prevDraft.trim() ? prevDraft.trim() + '\n' + d.text : d.text;
              const truncated = combined.length > 3500;
              this.myAnswer = truncated ? combined.slice(0, 3500) : combined;
              this.saveDraft();
              this.ocrInfo = d;
              if (truncated) {
                toastInfo('拼接后超出 3500 字上限，已自动截断保留前 3500 字');
              }
              if (prevDraft.trim()) {
                showUndoToast({
                  text: truncated
                    ? '已追加手写识别稿（超 3500 字已截断），可撤销恢复原稿'
                    : `已追加识别 ${d.char_count || countExamChars(d.text)} 字，可撤销恢复原稿`,
                  duration: 4500,
                  onUndo: () => {
                    if (qid) {
                      uni.setStorageSync('slDraft:' + qid, prevDraft);
                      if (this.detail && this.detail.id === qid) {
                        this.myAnswer = prevDraft;
                        this.saveDraft();
                      }
                    }
                    toastOk('已恢复原草稿');
                  },
                });
              } else if (!truncated) {
                toastOk(`已识别 ${d.char_count || countExamChars(d.text)} 字，请核对后提交批改`);
              }
            } else {
              toastInfo('未识别到手写正文，请重新拍摄清晰照片');
            }
          } catch (e) {
            toastErrFrom(e, '手写识别失败，请稍后重试');
          } finally {
            this.ocrLoading = false;
          }
        },
      });
    },
    // ---------- 大作文立意提纲速审 ----------
    outlineTone(verdict) {
      if (verdict === '准确深刻') return 'brand';
      if (verdict === '基本切题') return 'neutral';
      return 'warn';
    },
    toggleOutlineOpen() {
      this.outlineOpen = !this.outlineOpen;
      this.persistOutline();
    },
    persistOutline(qid) {
      const id = qid || (this.detail && this.detail.id);
      if (!id) return;
      const f = this.outlineForm || {};
      const hasInput = Boolean(
        (f.title && f.title.trim()) ||
        (f.thesis && f.thesis.trim()) ||
        (f.sub1 && f.sub1.trim()) ||
        (f.sub2 && f.sub2.trim()) ||
        (f.sub3 && f.sub3.trim())
      );
      if (!hasInput && !this.outlineRes && !this.outlineOpen) {
        uni.removeStorageSync('slOutline:' + id);
        return;
      }
      uni.setStorageSync('slOutline:' + id, {
        form: {
          title: f.title || '',
          thesis: f.thesis || '',
          sub1: f.sub1 || '',
          sub2: f.sub2 || '',
          sub3: f.sub3 || '',
        },
        res: this.outlineRes || null,
        open: Boolean(this.outlineOpen),
      });
    },
    async submitOutlineCheck() {
      const qid = this.detail && this.detail.id;
      if (!qid || this.outlineLoading) return;
      const f = this.outlineForm;
      const subs = [f.sub1, f.sub2, f.sub3].map((s) => (s || '').trim()).filter(Boolean);
      if (!f.thesis.trim() && !subs.length) {
        toastInfo('请至少填写核心总论点或分论点');
        return;
      }
      if (!(await this.ensureAccessForAi())) return;
      this.outlineLoading = true;
      try {
        const res = await checkShenlunOutline({
          qid,
          title: f.title,
          thesis: f.thesis,
          subTheses: subs,
        });
        if (!this._unmounted && this.detail && this.detail.id === qid) {
          this.outlineRes = res;
          this.persistOutline(qid);
        }
      } catch (e) {
        toastErrFrom(e, '立意速审失败，请稍后重试');
      } finally {
        this.outlineLoading = false;
      }
    },
    applyOutlineToEditor() {
      const imp = this.outlineRes && this.outlineRes.improved_outline;
      if (!imp) return;
      const lines = [];
      if (imp.title) lines.push(imp.title);
      if (imp.thesis) lines.push('\n【总论点】' + imp.thesis);
      (imp.sub_theses || []).forEach((s, i) => lines.push(`\n分论点${i + 1}：${s}`));
      const nextText = lines.join('\n').trim();
      const prevDraft = this.myAnswer || '';
      const qid = this.detail && this.detail.id;
      this.myAnswer = nextText;
      this.saveDraft();
      this.outlineOpen = false;
      if (qid) this.persistOutline(qid);
      if (prevDraft.trim() && prevDraft !== nextText) {
        showUndoToast({
          text: '已填入优化提纲骨架，原草稿可撤销恢复',
          duration: 4500,
          onUndo: () => {
            if (qid) {
              uni.setStorageSync('slDraft:' + qid, prevDraft);
              if (this.detail && this.detail.id === qid) {
                this.myAnswer = prevDraft;
                this.saveDraft();
              }
            }
            toastOk('已恢复原草稿');
          },
        });
      } else {
        toastOk('已将优化提纲填入作答框');
      }
    },
    // ---------- 二改提分 ----------
    focusAnswerEditor() {
      this.ansFocus = false;
      this.$nextTick(() => {
        this.ansFocus = true;
        // #ifdef H5
        if (typeof document !== 'undefined') {
          const box = document.querySelector('.d-ans-body .uni-scroll-view-wrap') || document.querySelector('.d-ans-body');
          if (box && typeof box.scrollTo === 'function') {
            box.scrollTo({ top: 0, behavior: 'smooth' });
          }
          const colR = document.querySelector('.d-col-r');
          if (colR && typeof window !== 'undefined' && window.innerWidth < 768 && typeof colR.scrollIntoView === 'function') {
            colR.scrollIntoView({ behavior: 'smooth', block: 'start' });
          }
          const ta = document.querySelector('.d-ta textarea') || document.querySelector('textarea.d-ta');
          if (ta && typeof ta.focus === 'function') {
            setTimeout(() => {
              try { ta.focus(); } catch (e) { /* ignore */ }
            }, 120);
          }
        }
        // #endif
      });
    },
    startRewrite(fromHist) {
      const rep = (fromHist && fromHist.report) || this.gradeReport;
      const parentId = (fromHist && fromHist.id) || this.lastAnswerId || 0;
      if (!rep && !parentId) return;
      const missed = missedPointsOf(rep);
      const prevScore =
        rep && rep.score !== undefined && rep.score !== null
          ? rep.score
          : (fromHist && fromHist.score !== undefined && fromHist.score !== null ? fromHist.score : null);
      this.rewriteParentId = parentId;
      this.rewriteMissedList = missed;
      this.rewritePrevScore = prevScore;
      const qid = this.detail && this.detail.id;
      if (qid) {
        uni.setStorageSync('slRewrite:' + qid, {
          parentId: this.rewriteParentId,
          missed,
          prevScore,
        });
      }
      toastInfo('已进入二改模式：请对照上方漏点修改后重新提交');
      this.focusAnswerEditor();
    },
    exitRewrite(qidArg) {
      const qid = qidArg || (this.detail && this.detail.id);
      this.rewriteParentId = 0;
      this.rewriteMissedList = [];
      this.rewritePrevScore = null;
      if (qid) uni.removeStorageSync('slRewrite:' + qid);
    },
    // ---------- 批改素材一键存笔记（防重防连点 + 切回笔记 Tab 自动刷新） ----------
    async saveMaterialAsNote(m) {
      if (!m || !m.content) return;
      const mid = m.id;
      if (mid !== undefined && mid !== null && (this.savingMatId === mid || this.savedMatIds.includes(mid))) return;
      if (mid !== undefined && mid !== null) this.savingMatId = mid;
      try {
        await request('/api/shenlun/notes', {
          method: 'POST',
          data: {
            uid: anonUid(),
            topic: m.topic || '',
            title: (m.type ? m.type + ' · ' : '') + (m.topic || '申论素材'),
            content: m.content + (m.source ? `\n（出处：${m.source}）` : ''),
          },
        });
        if (mid !== undefined && mid !== null && !this.savedMatIds.includes(mid)) {
          this.savedMatIds = this.savedMatIds.concat([mid]);
        }
        this.notesDirty = true;
        toastOk('已存入「素材/范文 → 我的笔记」');
      } catch (e) {
        toastErrFrom(e, '存入笔记失败');
      } finally {
        if (this.savingMatId === mid) this.savingMatId = 0;
      }
    },
    // ---------- 自由题批改（持久化 + SSE 流式 + 出结果自动折叠输入区） ----------
    restoreFreeDraft() {
      try {
        const saved = uni.getStorageSync('slFreeDraft');
        if (!saved || typeof saved !== 'object') return;
        if (FREE_QTYPES.includes(saved.qtype)) this.freeForm.qtype = saved.qtype;
        this.freeForm.maxScore = saved.maxScore != null ? String(saved.maxScore) : '';
        this.freeForm.wordLimit = saved.wordLimit != null ? String(saved.wordLimit) : '';
        this.freeForm.question = typeof saved.question === 'string' ? saved.question : '';
        this.freeForm.material = typeof saved.material === 'string' ? saved.material : '';
        this.freeForm.answer = typeof saved.answer === 'string' ? saved.answer : '';
        this.freeReport = saved.report && typeof saved.report === 'object' ? saved.report : null;
        this.freeResult = typeof saved.result === 'string' ? saved.result : '';
        this.freeInputCollapsed = Boolean(this.freeReport || this.freeResult);
      } catch (e) { /* ignore */ }
    },
    saveFreeDraft() {
      const f = this.freeForm;
      try {
        const hasData = Boolean(
          (f.question && f.question.trim()) ||
          (f.material && f.material.trim()) ||
          (f.answer && f.answer.trim()) ||
          f.maxScore ||
          f.wordLimit ||
          this.freeReport ||
          this.freeResult
        );
        if (!hasData) {
          uni.removeStorageSync('slFreeDraft');
          return;
        }
        uni.setStorageSync('slFreeDraft', {
          qtype: f.qtype,
          maxScore: f.maxScore,
          wordLimit: f.wordLimit,
          question: f.question,
          material: f.material,
          answer: f.answer,
          report: this.freeReport,
          result: this.freeResult,
        });
      } catch (e) { /* ignore */ }
    },
    onFreeQtypeChange(idx) {
      const qt = FREE_QTYPES[idx];
      if (!qt) return;
      this.freeForm.qtype = qt;
      this.saveFreeDraft();
    },
    openFreeSheet() {
      this.freeForm.open = true;
    },
    startGradeTicker() {
      this.stopGradeTicker();
      this._gradeTicker = setInterval(() => {
        if (this.grading) this.gradeThinkingSecs += 1;
      }, 1000);
    },
    stopGradeTicker() {
      if (this._gradeTicker) {
        clearInterval(this._gradeTicker);
        this._gradeTicker = null;
      }
    },
    startFreeTicker() {
      this.stopFreeTicker();
      this._freeTicker = setInterval(() => {
        if (this.freeGrading) this.freeThinkingSecs += 1;
      }, 1000);
    },
    stopFreeTicker() {
      if (this._freeTicker) {
        clearInterval(this._freeTicker);
        this._freeTicker = null;
      }
    },
    abortGrading() {
      if (this._gradeAbort) {
        try { this._gradeAbort.abort(); } catch (e) { /* ignore */ }
        this._gradeAbort = null;
      }
      this.stopGradeTicker();
      this.grading = false;
      this.gradeThinkingSecs = 0;
    },
    abortFreeGrading() {
      if (this._freeGradeAbort) {
        try { this._freeGradeAbort.abort(); } catch (e) { /* ignore */ }
        this._freeGradeAbort = null;
      }
      this.stopFreeTicker();
      this.freeGrading = false;
      this.freeThinkingSecs = 0;
    },
    formatGradeError(e) {
      const raw = String((e && (e.message || e.errMsg)) || '');
      const is429 = (e && e.status === 429) || /\b429\b|请求过于频繁|限流|太快/.test(raw);
      if (is429) {
        const ra = e && Number(e.retryAfter);
        if (Number.isFinite(ra) && ra > 0) {
          return `批改触发频控，请冷却 ${ra} 秒后点击「重新批改」`;
        }
        const mSec = raw.match(/(\d+)\s*秒/);
        if (mSec) return `批改触发频控，请冷却 ${mSec[1]} 秒后点击「重新批改」`;
        const mMin = raw.match(/(\d+)\s*分钟/);
        if (mMin) return `批改触发频控（${mMin[1]} 分钟内次数达上限），请稍后点击「重新批改」`;
        return '批改请求过于频繁，请冷却约 1 分钟后再点击「重新批改」';
      }
      return humanErrorText(e, '批改失败，请稍后重试');
    },
    async submitFreeGrade() {
      const f = this.freeForm;
      if (this.freeGrading) return;
      if (!f.question.trim() || !f.answer.trim()) {
        toastInfo('请填写题目要求与你的作答内容');
        return;
      }
      if (!(await this.ensureAccessForAi())) return;
      this.abortFreeGrading();
      const ac = typeof AbortController !== 'undefined' ? new AbortController() : null;
      this._freeGradeAbort = ac;
      this.freeGrading = true;
      this.freePrecheck = null;
      this.freeThinkingSecs = 0;
      this.freeGradeError = '';
      this.freeReport = null;
      this.freeResult = '';
      this.startFreeTicker();
      try {
        const d = await streamShenlunGradeFree(
          {
            qtype: f.qtype,
            question: f.question,
            material: f.material,
            answer: f.answer,
            maxScore: Number(f.maxScore) || undefined,
            wordLimit: Number(f.wordLimit) || undefined,
          },
          {
            signal: ac ? ac.signal : undefined,
            onPrecheck: (pre) => {
              if (!this._unmounted) this.freePrecheck = pre;
            },
            onThinking: (secs) => {
              if (!this._unmounted && secs > this.freeThinkingSecs) this.freeThinkingSecs = secs;
            },
            onReport: (rep) => {
              if (!this._unmounted) {
                this.freeReport = rep.report || null;
                this.freeResult = rep.result || '';
              }
            },
          },
        );
        if (!this._unmounted) {
          this.freeReport = d.report || null;
          this.freeResult = d.result || '';
          this.freeInputCollapsed = true;
          this.saveFreeDraft();
        }
      } catch (e) {
        if (e && e.name === 'AbortError') return;
        const msg = this.formatGradeError(e);
        if (!this._unmounted) {
          this.freeGradeError = msg;
          toastErr(msg);
        }
      } finally {
        if (this._freeGradeAbort === ac) this._freeGradeAbort = null;
        this.stopFreeTicker();
        this.freeGrading = false;
        this.freeThinkingSecs = 0;
      }
    },
    async grade() {
      const qid = this.detail && this.detail.id;
      const ans = (this.myAnswer || '').trim();
      if (!qid || this.grading || !ans) return;
      if (!(await this.ensureAccessForAi())) return;
      this.abortGrading();
      const ac = typeof AbortController !== 'undefined' ? new AbortController() : null;
      this._gradeAbort = ac;
      this.grading = true;
      this.gradeThinkingSecs = 0;
      this.gradeError = '';
      this.gradePrecheck = null;
      this.gradeReport = null;
      this.gradeResult = '';
      this.stopTimer();
      this.startGradeTicker();
      try {
        const d = await streamShenlunGrade({
          qid,
          answer: this.myAnswer,
          parentId: this.rewriteParentId || undefined,
          signal: ac ? ac.signal : undefined,
          onPrecheck: (pre) => {
            if (!this._unmounted && this.detail && this.detail.id === qid) this.gradePrecheck = pre;
          },
          onThinking: (secs) => {
            if (!this._unmounted && this.detail && this.detail.id === qid && secs > this.gradeThinkingSecs) {
              this.gradeThinkingSecs = secs;
            }
          },
          onReport: (rep) => {
            if (!this._unmounted && this.detail && this.detail.id === qid) {
              this.gradeReport = rep.report || null;
              this.gradeResult = rep.result || '';
              this.lastAnswerId = rep.answer_id || 0;
              this.recMaterials = rep.recommended_materials || (rep.report && rep.report.recommended_materials) || [];
            }
          },
        });
        // 保留当前编辑框文本方便二改提分，同时清除本题二改上下文
        this.exitRewrite(qid);
        if (!this._unmounted && this.detail && this.detail.id === qid) {
          this.gradeReport = d.report || null;
          this.gradeResult = d.result || '';
          this.lastAnswerId = d.answer_id || 0;
          this.showDiff = false;
          this.recMaterials = d.recommended_materials || (d.report && d.report.recommended_materials) || [];
          this.loadHistory(qid);
          if (this.paper) this.loadPaperSummary();
        } else if (!this._unmounted) {
          toastOk('AI 批改已完成，可前往「作答记录」查看');
        }
      } catch (e) {
        if (e && e.name === 'AbortError') return;
        const msg = this.formatGradeError(e);
        if (!this._unmounted && this.detail && this.detail.id === qid) {
          this.gradeError = msg;
        }
        toastErr(msg);
      } finally {
        if (this._gradeAbort === ac) this._gradeAbort = null;
        this.stopGradeTicker();
        this.grading = false;
        this.gradeThinkingSecs = 0;
      }
    },
  },
};
</script>

<style scoped>
.page { padding: var(--sp-16) var(--page-x) var(--sp-48); }
.page.is-detail { padding-bottom: var(--sp-16); }
.seg { margin-bottom: var(--sp-12); }
.chips { margin-bottom: var(--sp-12); }
.grow { flex: 1; min-width: 0; }
.fltbar { display: flex; align-items: center; gap: var(--sp-8); margin-bottom: var(--sp-12); flex-wrap: wrap; }
.fltbar .chips { flex: 1; min-width: 0; margin-bottom: 0; }
.m-fltbar { flex-direction: column; align-items: stretch; gap: var(--sp-8); }
.m-fltbar .m-chips { width: 100%; flex: none; }
.m-flt-act { display: flex; justify-content: flex-end; }
@media (min-width: 768px) {
  .m-fltbar { flex-direction: row; align-items: center; }
  .m-fltbar .m-chips { flex: 1; width: auto; min-width: 0; }
}
/* kg-tag 内部 .kg-tag__t 已自带单行省略；外层不再加 overflow:hidden 以免裁剪 .tappable::after 热区 */
.paper-tag { max-width: 60%; }
.tappable { cursor: pointer; position: relative; }
.tappable::after { content: ''; position: absolute; left: 0; right: 0; top: 50%; height: 40px; transform: translateY(-50%); }
.more { margin-top: var(--sp-8); }
.back { margin-bottom: var(--sp-8); align-self: flex-start; }
.ellip { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ellip3 { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 3; overflow: hidden; }

.sheet-body { padding-bottom: var(--sp-8); }
.sheet-k { display: block; font-size: var(--fs-caption); color: var(--ink-3); margin: var(--sp-12) 0 var(--sp-8); }
.sheet-foot { display: flex; gap: var(--sp-12); }
.sheet-body :deep(.wd-radio-group) { display: flex; flex-wrap: wrap; gap: var(--sp-8); --wot-radio-label-color: var(--ink); --wot-radio-button-bg: var(--fill); --wot-radio-button-border: var(--line); }

/* 卡间距由全局 .kg-cards 统一提供（gap + 卡外边距清零），勿再叠加兄弟边距 */
.q-top { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); }
.q-tags { display: flex; align-items: center; gap: var(--sp-8); flex: 1; min-width: 0; flex-wrap: wrap; }
.q-top-r { display: flex; align-items: center; gap: var(--sp-4); flex-shrink: 0; }
.q-paper { font-size: var(--fs-caption); color: var(--ink-2); }
.star-btn { width: var(--hit-min); height: var(--hit-min); margin: calc((var(--hit-min) - 20px) / -2) 0; display: flex; align-items: center; justify-content: center; flex-shrink: 0; border-radius: var(--r-full); cursor: pointer; transition: transform var(--dur-instant) var(--ease-standard); }
.star-btn:active { transform: scale(0.9); }
.q-text { display: block; margin-top: var(--sp-8); font-size: var(--fs-body); line-height: var(--lh-question); color: var(--ink); }
.q-text.link { color: var(--brand-text); }
.q-item, .m-item { display: flex; flex-direction: column; }
.q-foot { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); margin-top: auto; padding-top: var(--sp-8); }
.q-meta { font-size: var(--fs-caption); color: var(--ink-3); flex: 1; min-width: 0; }

.d-card { margin-bottom: var(--card-gap); }
.d-h { display: block; font-size: var(--fs-h3); font-weight: 600; color: var(--ink); margin-top: var(--sp-12); }
.d-q { display: block; margin-top: var(--sp-8); font-size: var(--fs-body); line-height: var(--lh-question); color: var(--ink); white-space: pre-wrap; }
.d-toggle { display: flex; align-items: center; justify-content: space-between; min-height: var(--hit-min); cursor: pointer; }
.d-toggle .d-h { margin-top: 0; }
.d-toggle.ref .ref-t { color: var(--brand-text); }
.fold-ico { flex-shrink: 0; transition: transform var(--dur-fast) var(--ease-standard); }
.flip { transform: rotate(180deg); }
.d-mat { display: block; font-size: var(--fs-sub); line-height: var(--lh-body); color: var(--ink-2); white-space: pre-wrap; }

/* ≥768 双栏独立滚动；材料卡外壳与头部固定，仅内部 .d-l-body 滚动；窄屏材料区限高内滚，作答区顺接在下方 */
.d-cols { display: flex; flex-direction: column; gap: var(--card-gap); }
.d-col { min-width: 0; }
.d-col-l, .d-col-r { display: flex; flex-direction: column; min-width: 0; }
.d-card-l, .d-card-r { display: flex; flex-direction: column; min-height: 0; flex: 1; margin-bottom: 0; box-sizing: border-box; }
.d-l-hd { flex-shrink: 0; padding-bottom: var(--sp-8); border-bottom: 1px solid var(--line); }
.d-paper { display: block; font-size: var(--fs-sub); font-weight: 500; line-height: var(--lh-sub); color: var(--ink); word-break: break-word; }
.q-meta-bar { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); margin-top: var(--sp-8); flex-wrap: wrap; }
.q-meta-acts { display: flex; align-items: center; gap: var(--sp-4); flex-shrink: 0; }
.d-l-body { flex: 1; min-height: 0; max-height: 52vh; overflow-y: auto; overscroll-behavior: contain; }
.d-l-body .d-h:first-child { margin-top: var(--sp-8); }
.d-ans-body { flex: 1; min-height: 0; }
:deep(.d-l-body .uni-scroll-view),
:deep(.d-ans-body .uni-scroll-view) { overscroll-behavior: contain; }
@media (min-width: 768px) {
  .d-cols { flex-direction: row; align-items: stretch; gap: var(--sp-16); }
  .d-col, .d-col-l, .d-col-r { flex: 1 1 0; }
  .d-card-l, .d-card-r { height: 100%; box-sizing: border-box; }
  .d-l-body { max-height: none; }
}
/* 窄屏单列：作答头吸顶，字数统计滚出材料区后仍可见 */
@media (max-width: 767.9px) {
  .d-ans-h { position: sticky; top: var(--window-top, 0px); z-index: var(--z-sticky); background: var(--card); border-radius: var(--r-md) var(--r-md) 0 0; margin: calc(var(--card-pad, 14px) * -1) calc(var(--card-pad, 14px) * -1) 0; padding: var(--card-pad, 14px) var(--card-pad, 14px) var(--sp-8); }
}

.d-ans-h { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); flex-shrink: 0; }
.d-ans-h .d-h { margin-top: 0; }
.rec-cta { display: block; margin-top: var(--sp-8); font-size: var(--fs-caption); color: var(--brand-text); }
.d-save { font-size: var(--fs-caption); color: var(--ink-3); }
.d-save.near, .d-save.under { color: var(--warn-strong); }
.d-save.over { color: var(--bad-strong); font-weight: 600; }
.draft-warn { margin-top: var(--sp-8); padding: var(--sp-4) var(--sp-12); border-radius: var(--r-sm); background: var(--warn-soft); border: 1px solid var(--warn-line); display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); }
.draft-warn-t { font-size: var(--fs-caption); color: var(--warn-strong); }
.draft-warn-act { flex-shrink: 0; font-size: var(--fs-caption); font-weight: var(--fw-semibold); color: var(--brand-text); cursor: pointer; }
.resume-bar { margin-top: var(--sp-8); padding: var(--sp-8) var(--sp-12); border-radius: var(--r-sm); background: var(--brand-soft); border: 1px solid var(--brand-soft-2); display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); flex-wrap: wrap; }
.resume-bar-t { font-size: var(--fs-caption); font-weight: var(--fw-semibold); color: var(--brand-text); }
.resume-bar-acts { display: flex; align-items: center; gap: var(--sp-8); flex-wrap: wrap; }
.diff-card { margin-top: var(--sp-12); border-top: 1px solid var(--line); }
.diff-hd-l { display: flex; align-items: center; gap: var(--sp-8); flex-wrap: wrap; }
.diff-stat { font-size: var(--fs-caption); color: var(--ink-3); }
.diff-list { display: flex; flex-direction: column; gap: var(--sp-4); padding-bottom: var(--sp-8); }
.diff-row { display: flex; align-items: flex-start; gap: var(--sp-8); padding: var(--sp-4) var(--sp-8); border-radius: var(--r-xs); font-size: var(--fs-sub); line-height: var(--lh-sub); color: var(--ink-2); }
.diff-row.is-add { background: var(--ok-soft); color: var(--ok-strong); }
.diff-row.is-del { background: var(--bad-soft); color: var(--bad-strong); text-decoration: line-through; }
.diff-mark { flex-shrink: 0; font-weight: var(--fw-semibold); width: 12px; text-align: center; }
.diff-txt { flex: 1; white-space: pre-wrap; word-break: break-word; }
.free-fold-bar { display: flex; align-items: center; justify-content: space-between; min-height: 36px; padding: var(--sp-4) var(--sp-12); border-radius: var(--r-sm); background: var(--brand-soft); cursor: pointer; }
.free-fold-t { font-size: var(--fs-caption); font-weight: var(--fw-semibold); color: var(--brand-text); }
.free-inputs { display: flex; flex-direction: column; gap: var(--sp-8); }
.d-ta { width: 100%; box-sizing: border-box; min-height: 160px; margin-top: var(--sp-8); padding: var(--sp-12); background: var(--fill); border-radius: var(--r-sm); color: var(--ink); font-size: var(--fs-body); line-height: var(--lh-body); }
.grade-btn { margin-top: var(--sp-12); }
.sl-sync { display: flex; align-items: center; gap: var(--sp-8); min-height: 40px; margin-top: var(--sp-8); padding: var(--sp-4) var(--sp-12); border-radius: var(--r-sm); background: var(--brand-soft); box-sizing: border-box; cursor: pointer; }
.sl-sync-t { flex: 1; font-size: var(--fs-caption); color: var(--ink-2); line-height: var(--lh-caption); }
.sl-sync-go { flex-shrink: 0; font-size: var(--fs-caption); font-weight: 600; color: var(--brand-text); }
.d-grade { margin-top: var(--sp-4); }
.g-note { font-size: var(--fs-caption); font-weight: 400; color: var(--ink-3); }
.g-body { display: block; margin-top: var(--sp-8); font-size: var(--fs-sub); line-height: var(--lh-body); color: var(--ink); white-space: pre-wrap; }
.hist-item { padding: var(--sp-8) 0; border-top: 1px solid var(--line); cursor: pointer; }
.hist-time { display: block; font-size: var(--fs-caption); color: var(--ink-3); }
.hist-ans { display: block; margin-top: var(--sp-4); font-size: var(--fs-sub); line-height: var(--lh-sub); color: var(--ink); white-space: pre-wrap; }
.hist-res { display: block; margin-top: var(--sp-4); font-size: var(--fs-caption); line-height: var(--lh-sub); color: var(--ink-2); white-space: pre-wrap; }
.d-ref, .d-notes { display: block; margin-top: var(--sp-8); font-size: var(--fs-sub); line-height: var(--lh-body); color: var(--ink); white-space: pre-wrap; }
.d-notes { color: var(--ink-2); }
.d-nav { flex-shrink: 0; display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); margin-top: var(--sp-8); }
.d-nav-pos { font-size: var(--fs-sub); color: var(--ink-2); }

/* 申论批改 2.0：套卷估分 / 分段材料溯源 / 工具条 / OCR / 提纲速审 / 二改 */
.paper-sum { margin-bottom: var(--sp-12); }
.ps-top { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); }
.ps-title { font-size: var(--fs-sub); font-weight: var(--fw-semibold); color: var(--ink); }
.ps-stat { font-size: var(--fs-caption); color: var(--brand-text); }
.ps-mid { margin-top: var(--sp-4); }
.ps-score { font-size: var(--fs-sub); color: var(--ok-strong); font-weight: var(--fw-medium); }
.ps-hint { font-size: var(--fs-caption); color: var(--ink-3); }

.mat-hd-r { display: flex; align-items: center; gap: var(--sp-8); }
.mat-clr { font-size: var(--fs-caption); color: var(--brand-text); cursor: pointer; }
.mat-secs { display: flex; flex-direction: column; gap: var(--sp-12); }
.mat-sec { padding: var(--sp-8) var(--sp-12); border-radius: var(--r-sm); background: var(--bg); border: 1px solid var(--line); scroll-margin-top: 72px; }
.mat-sec.is-ref { border-color: var(--brand-soft-2); }
.mat-sec.is-hit { border-color: var(--warn); background: var(--warn-soft); }
.mat-sec-hd { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); margin-bottom: var(--sp-4); }
.mat-sec-t { font-size: var(--fs-caption); font-weight: var(--fw-semibold); color: var(--ink-2); }
.mat-sec-tag { padding: 2px var(--sp-8); border-radius: var(--r-full); background: var(--brand-soft); color: var(--brand-text); font-size: var(--fs-caption); }
.mat-hl { background: var(--hl-bg); color: var(--hl-ink); border-radius: 2px; padding: 0 2px; scroll-margin-top: 72px; }

.sl-tools { display: flex; flex-wrap: wrap; align-items: center; gap: var(--sp-8); margin-top: var(--sp-8); }
.ocr-bar { margin-top: var(--sp-8); padding: var(--sp-8) var(--sp-12); border-radius: var(--r-sm); background: var(--info-soft); border: 1px solid var(--info-line); }
.ocr-top { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); }
.ocr-t { flex: 1; font-size: var(--fs-caption); color: var(--info-strong); line-height: var(--lh-caption); }
.ocr-close { flex-shrink: 0; font-size: var(--fs-caption); color: var(--brand-text); cursor: pointer; }
.ocr-spans { display: flex; flex-wrap: wrap; gap: var(--sp-4); margin-top: var(--sp-4); }
.ocr-k { font-size: var(--fs-caption); color: var(--ink-2); }
.ocr-chip { padding: 2px var(--sp-8); border-radius: var(--r-xs); background: var(--warn-soft); color: var(--warn-strong); font-size: var(--fs-caption); }

.ol-box { margin-top: var(--sp-8); padding: var(--sp-12); border-radius: var(--r-md); background: var(--bg); border: 1px solid var(--line); display: flex; flex-direction: column; gap: var(--sp-8); }
.ol-h { font-size: var(--fs-sub); font-weight: var(--fw-semibold); color: var(--ink); }
.ol-res { padding-top: var(--sp-8); border-top: 1px solid var(--line); display: flex; flex-direction: column; gap: var(--sp-4); }
.ol-res-top { display: flex; gap: var(--sp-8); align-items: center; }
.ol-line { font-size: var(--fs-sub); color: var(--ink-2); line-height: var(--lh-sub); }
.ol-sub { padding: var(--sp-4) var(--sp-8); border-radius: var(--r-xs); background: var(--card); }
.ol-sub-t { font-size: var(--fs-caption); color: var(--ink-2); line-height: var(--lh-caption); }
.ol-imp { margin-top: var(--sp-4); padding: var(--sp-8); border-radius: var(--r-sm); background: var(--brand-soft); display: flex; flex-direction: column; gap: var(--sp-4); }
.ol-imp-h { font-size: var(--fs-caption); font-weight: var(--fw-semibold); color: var(--brand-text); }

.rw-bar { margin-top: var(--sp-8); padding: var(--sp-8) var(--sp-12); border-radius: var(--r-sm); background: var(--warn-soft); border: 1px solid var(--warn-line); }
.rw-top { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); }
.rw-title { flex: 1; font-size: var(--fs-caption); font-weight: var(--fw-semibold); color: var(--warn-strong); }
.rw-exit { flex-shrink: 0; font-size: var(--fs-caption); color: var(--ink-2); cursor: pointer; }
.rw-chips { display: flex; flex-wrap: wrap; gap: var(--sp-4); margin-top: var(--sp-4); }
.rw-chip { padding: 2px var(--sp-8); border-radius: var(--r-full); background: var(--card); color: var(--bad-strong); font-size: var(--fs-caption); cursor: pointer; }

.hist-top { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); }
.hist-tags { display: flex; align-items: center; gap: var(--sp-4); flex-wrap: wrap; }
.ref-sample, .ref-pts { margin-top: var(--sp-12); padding-top: var(--sp-8); border-top: 1px solid var(--line); }
.ref-sub-h { display: block; font-size: var(--fs-caption); font-weight: var(--fw-semibold); color: var(--brand-text); margin-bottom: var(--sp-4); }
.ref-pt-line { display: flex; gap: var(--sp-4); margin-top: var(--sp-4); font-size: var(--fs-caption); line-height: var(--lh-caption); }
.ref-pt-k { flex-shrink: 0; color: var(--brand-text); font-weight: var(--fw-semibold); }
.ref-pt-v { flex: 1; color: var(--ink-2); }
.free-nums { display: flex; gap: var(--sp-8); }

.m-topic { font-size: var(--fs-body); font-weight: 600; color: var(--ink); }
.m-content { display: block; margin-top: var(--sp-8); font-size: var(--fs-sub); line-height: var(--lh-body); color: var(--ink); white-space: pre-wrap; }
.m-foot { display: flex; align-items: center; gap: var(--sp-8); margin-top: var(--sp-4); }
.m-src { font-size: var(--fs-caption); color: var(--ink-3); max-width: 60%; }

/* 热点三段式 */
.hot-seg { margin-top: var(--sp-8); }
.hot-seg-name { display: block; font-size: var(--fs-caption); font-weight: var(--fw-semibold); color: var(--brand-text); margin-bottom: var(--sp-4); }
.hot-more { color: var(--ink-3); cursor: pointer; }
.hot-line { display: flex; align-items: flex-start; gap: var(--sp-8); padding: var(--sp-4) 0; }
.hot-line + .hot-line { border-top: 1px solid var(--line); }
.hot-line-t { flex: 1; font-size: var(--fs-sub); line-height: var(--lh-body); color: var(--ink); white-space: pre-wrap; }

/* 我的笔记 */
.note-topic { display: block; margin-top: var(--sp-4); font-size: var(--fs-caption); color: var(--ink-3); }
.note-form { display: flex; flex-direction: column; gap: var(--sp-8); }
.sheet-k { font-size: var(--fs-caption); color: var(--ink-3); }
.note-input { height: var(--input-h); padding: 0 var(--sp-12); border: 1px solid var(--line); border-radius: var(--r-md); font-size: var(--fs-body); color: var(--ink); background: var(--card); box-sizing: border-box; }
.note-ta { width: 100%; box-sizing: border-box; min-height: 100px; padding: var(--sp-8) var(--sp-12); border: 1px solid var(--line); border-radius: var(--r-md); font-size: var(--fs-body); line-height: var(--lh-body); color: var(--ink); background: var(--card); }

/* #ifdef H5 */
@media (min-width: 768px) {
  .page { max-width: 720px; margin: 0 auto; }
  .seg { max-width: 480px; }
  .qgrid, .mgrid, .rgrid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); align-items: stretch; }
}
@media (min-width: 900px) {
  .page { max-width: 1064px; margin: 0 auto; }
  .d-ta { min-height: 320px; }
  .hist-item:hover { background: var(--fill); }
}
/* #endif */
</style>

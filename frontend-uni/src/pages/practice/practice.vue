<template>
  <view class="page" :class="{ 'has-bar': session }">
    <!-- 加载失败 / 骨架（本页仅承载答题会话，选题在首页） -->
    <kg-empty-state
      v-if="!session && loadState === 'fail'"
      icon="wifi-off"
      title="题目加载失败"
      :desc="loadFailMsg || '网络不稳定或服务暂时无响应'"
      cta-text="重试"
      :secondary-text="backLabel"
      @cta="retryStart"
      @secondary="quit"
    />
    <view v-else-if="!session" class="pskel">
      <kg-skeleton preset="lines" />
      <text class="pskel-hint" role="status">{{ loadHint }}</text>
      <kg-button variant="text" size="md" @click="quit">{{ backLabel }}</kg-button>
    </view>

    <!-- 作答（T3） -->
    <kg-two-col v-if="session && cur" :class="{ 'has-side-mat': !!(matInfo && matInfo.material) }" tablet :wide-aside="!!(matInfo && matInfo.material)">
      <template #main>
        <view v-if="(beiMode || timedMode || examMode || deferMode) && !resultSent" class="modechips">
          <kg-tag v-if="beiMode" tone="brand">背题模式</kg-tag>
          <kg-tag v-if="timedMode && !beiMode && !examMode" tone="info">限时训练</kg-tag>
          <kg-tag v-if="examMode" tone="bad">模考态 · 交卷统一判分</kg-tag>
          <kg-tag v-if="deferMode && !examMode" tone="bad">整组作答 · 提交后统一看解析</kg-tag>
        </view>
        <view class="topbar">
          <view class="top-mod" role="button" aria-label="打开答题卡" @click="cardOpen = true">
            <kg-tag tone="module" :module="cur.module">{{ modName(cur.module) }}</kg-tag>
            <text class="pos num">{{ idx + 1 }}/{{ items.length }}</text>
            <l-icon name="chevron-down" :size="16" tone="muted" />
          </view>
          <view class="hstats">
            <text class="timer num" :class="{ examleft: examMode, overtime: timedMode && !examMode && qsecs > targetSecs }">{{ examMode ? fmtSecs(examLeft) : timedMode ? (qsecs > targetSecs ? '超时+' + fmtSecs(qsecs - targetSecs) : fmtSecs(targetSecs - qsecs)) : fmtSecs(qsecs) }}</text>
            <text v-if="(!examMode && !deferMode) || resultSent" class="cnt okc num">✓{{ right }}</text>
            <text v-if="(!examMode && !deferMode) || resultSent" class="cnt badc num">✗{{ wrongCount }}</text>
            <view v-if="streak >= 3" class="cnt fire"><l-icon name="flame" :size="16" tone="streak" fill="currentColor" /><text class="num">{{ streak }}</text></view>
            <view class="icon-btn" role="button" aria-label="退出练习" hover-class="tool-hover" @click="quit"><l-icon name="log-out" :size="20" tone="ink-2" /></view>
          </view>
        </view>

        <kg-banner v-if="offline" class="top-banner" tone="warn" icon="plane" text="离线题包模式 · 本地判分，作答记录联网后自动同步（AI 讲解等需联网）" :closable="false" />
        <kg-banner v-if="leadHint && idx === 0" class="lead-tag" tone="info" :text="leadHint" @close="leadHint = ''" />
        <kg-banner v-if="!exclHintDone && !beiMode && !picked && optList.length" class="lead-tag" tone="info" icon="lightbulb" text="提示：长按选项可划掉排除（手机/平板均适用）" @close="dismissExclHint" />

        <view :key="qAnimKey" :class="qEnterClass" @touchstart="onSwipeStart" @touchend="onSwipeEnd">
          <kg-question-card :q="qCard" :index="idx" :total="items.length" :font-level="fontLv" :show-module="false" :law-status="cur.law_status || ''">
            <template v-if="qSegs && !matInfo" #stem>
              <text v-for="(s, si) in qSegs" :key="si" :class="{ qhl: s.hl }">{{ s.t }}</text>
            </template>
            <text v-if="qSegs && qSegs.some(s => s.hl)" class="qhl-tip">已标注题干重点（解析涉及的关键数字/关键词），对照检查是否找对了信息</text>
            <kg-option-group
              :options="optList"
              :model-value="picked ? ansKeys(picked) : multiSel"
              :answer="ansKeys(cur.answer)"
              :revealed="(!!picked || beiMode) && !examMode && (!deferMode || resultSent)"
              :excluded="cur._excl || []"
              :readonly="beiMode"
              :multiple="isMulti"
              :font-level="fontLv"
              @select="pick"
              @exclude="toggleExclOpt"
            />
            <view v-if="isMulti && !picked && !beiMode" class="multi-bar">
              <text class="multi-hint">多选题：选完所有正确项后确认</text>
              <kg-button variant="primary" size="lg" :disabled="!multiSel.length" @click="confirmMulti">确认答案{{ multiSel.length ? '（' + multiSel.length + '）' : '' }}</kg-button>
            </view>
          </kg-question-card>
        </view>

        <view v-if="(picked || beiMode) && !examMode && (!deferMode || resultSent)" class="after" @touchstart="onSwipeStart" @touchend="onSwipeEnd">
          <kg-banner
            :tone="beiMode || isAnswerRight(picked, cur.answer) ? 'ok' : 'bad'"
            :text="beiMode ? '背题模式 · 答案 ' + cur.answer : isAnswerRight(picked, cur.answer) ? '回答正确' + (streak >= 3 ? ' · 连对 ' + streak + ' 题！' : '') : '正确答案 ' + cur.answer + (cur._saved ? ' · 已自动存入错题本' : '')"
            :action-text="!beiMode && picked === cur.answer && autoTimer ? '看解析' : ''"
            :closable="false"
            @action="stayHere"
          />
          <kg-analysis-card
            :key="(cur.id || 'q') + '-' + idx"
            :answer="cur.answer"
            :picked="beiMode ? '' : picked"
            :analysis="mainExplanation"
            :stats="anaStats"
            :source="cur.source || ''"
            :tags="kpTags"
            :badge-text="cur.hs_explanation ? '花生十三方法' : ''"
            ai-action-text="用花生十三方法详解这道题"
          >
            <template #social>
              <text v-if="timedMode && !beiMode && cur._secs != null" class="tm-cmp num" :class="{ over: cur._secs > targetSecs }">用时 {{ cur._secs }}s / 目标 {{ targetSecs }}s</text>
              <view v-if="cur.hs_explanation" class="hs-rate" :class="{ 'is-up': hsRated[cur.id] === 'up', 'is-down': hsRated[cur.id] === 'down' }">
                <text class="hs-rate-t">{{ hsRated[cur.id] ? (hsRated[cur.id] === 'up' ? '已赞有用 · 再点可取消' : '已反馈有误 · 再点可取消') : '花生十三方法解析' }}</text>
                <kg-button variant="ghost" size="sm" icon="thumbs-up" @click="rateHs(cur, true)">有用</kg-button>
                <kg-button variant="ghost" size="sm" tone="bad" icon="thumbs-down" @click="rateHs(cur, false)">有误</kg-button>
              </view>
              <q-social-bar v-if="cur.id && !cur._sz" :question-id="cur.id" />
            </template>
          </kg-analysis-card>
          <view v-if="picked && picked !== cur.answer" class="reasons" role="group" aria-label="错因自评">
            <text class="rz-t">错因自评（选填）</text>
            <view
              v-for="rz in REASONS"
              :key="rz"
              class="rz"
              :class="{ on: cur._reason === rz }"
              role="button"
              :aria-pressed="cur._reason === rz ? 'true' : 'false'"
              @click="setReason(rz)"
            >{{ rz }}</view>
          </view>
          <kg-card v-if="cur.xp_explanation" variant="soft" class="xp-card">
            <text class="xp-k">{{ cur.xp_school || '第二名师视角' }}</text>
            <rich-text class="xp-b q-text" :nodes="renderAuxMd(cur.xp_explanation)" />
          </kg-card>
          <kg-card v-if="cur.hs_explanation && cur.explanation && !isExplanationCovered(cur.hs_explanation, cur.explanation)" variant="soft" class="xp-card">
            <text class="xp-k">解析</text>
            <rich-text class="xp-b q-text" :nodes="renderAuxMd(cur.explanation)" />
          </kg-card>
          <view class="deep-acts">
            <kg-button v-if="curAskSeen" variant="ghost" size="md" block @click="openSeenAsk">回看 AI 详解</kg-button>
            <kg-button v-if="cur && cur.id && !cur._sz" variant="ghost" size="md" block icon="shuffle" :loading="variantLoading" @click="practiceVariants">练同模板变式题</kg-button>
            <kg-button variant="secondary" size="md" block icon="sparkles" @click="deepExplain">用花生十三方法详解这道题</kg-button>
            <kg-button v-if="!cur._sz" variant="text" size="sm" @click="reportQuestion">{{ cur._reported ? '已提交纠错，感谢反馈' : '题目有问题？纠错' }}</kg-button>
          </view>
        </view>

        <kg-action-bar
          layout="answer"
          :index="idx"
          :total="items.length"
          :primary-text="barPrimary.text"
          :disabled="barPrimary.disabled"
          @primary="barPrimary.go()"
        >
          <template #tools>
            <view class="kg-tool" :class="{ dis: idx === 0 }" role="button" aria-label="上一题" :aria-disabled="idx === 0 ? 'true' : 'false'" hover-class="tool-hover" @click="idx > 0 && jumpTo(idx - 1)">
              <l-icon name="chevron-left" :size="24" tone="ink-2" />
            </view>
            <!-- #ifdef H5 -->
            <view class="kg-tool qsp-trig" :class="{ 'on-brand': scratchOpen }" role="button" :aria-label="scratchOpen ? '收起草稿本' : '打开草稿本'" :aria-pressed="scratchOpen ? 'true' : 'false'" hover-class="tool-hover" @click="toggleScratch">
              <l-icon name="pen-line" :size="22" :tone="scratchOpen ? 'brand-text' : 'ink-2'" />
              <view v-if="curHasDraft && !scratchOpen" class="qsp-dot" />
            </view>
            <!-- #endif -->
            <view v-if="!examMode" class="kg-tool kg-tool--m kg-tool--ai qsp-trig" :class="{ 'on-brand': sideAiOpen }" role="button" aria-label="AI 助教" :aria-pressed="sideAiOpen ? 'true' : 'false'" hover-class="tool-hover" @click="openSideAi">
              <l-icon name="sparkles" :size="22" tone="brand-text" />
              <view v-if="curHasSideAi && !sideAiOpen" class="qsp-dot" />
            </view>
            <view class="kg-tool" :class="{ on: isFav }" role="button" :aria-label="isFav ? '取消收藏' : '收藏本题'" :aria-pressed="isFav ? 'true' : 'false'" hover-class="tool-hover" @click="toggleFav">
              <l-icon :class="{ 'kg-icon-pop': favPop }" name="star" :size="24" :tone="isFav ? 'warn' : 'ink-2'" :fill="isFav ? 'currentColor' : 'none'" />
            </view>
            <view v-if="!examMode && cur && cur.id && !cur._sz" class="kg-tool kg-tool--narrow-hide" role="button" aria-label="已会，排除此题" hover-class="tool-hover" @click="excludeCurrentQuestion">
              <l-icon name="eye-off" :size="22" tone="ink-2" />
            </view>
            <view class="kg-tool" role="button" aria-label="练习工具" hover-class="tool-hover" @click="toolsOpen = true">
              <l-icon name="sliders-horizontal" :size="24" tone="ink-2" />
            </view>
            <view class="kg-tool kg-tool--m" role="button" aria-label="答题卡" hover-class="tool-hover" @click="cardOpen = true">
              <l-icon name="clipboard-list" :size="24" tone="ink-2" />
            </view>
          </template>
        </kg-action-bar>
      </template>

      <!-- #ifdef H5 -->
      <template #aside>
        <kg-card v-if="matInfo && matInfo.material" class="side-card side-mat">
          <view class="side-h">
            <text class="side-t">材料对照</text>
            <kg-tag v-if="qCard.groupSeq" tone="neutral">同材料 {{ qCard.groupSeq }}</kg-tag>
            <text v-else class="side-hint">平板 / 桌面分栏</text>
          </view>
          <view class="side-mat-body q-text">{{ matInfo.material }}</view>
        </kg-card>
        <kg-card class="side-card">
          <view class="side-h">
            <text class="side-t">答题卡</text>
            <text class="acard-foot num">已答 {{ answeredCount }}/{{ items.length }}<template v-if="(!examMode && !deferMode) || resultSent"> · 正确 {{ right }}</template></text>
          </view>
          <view class="acard-grid side-grid">
            <view
              v-for="(q, i) in items"
              :key="i"
              class="acard-n num"
              :class="acardClass(q, i)"
              role="button"
              :aria-label="'第 ' + (i + 1) + ' 题'"
              @click="jumpTo(i)"
            >{{ i + 1 }}</view>
          </view>
          <kg-button v-if="(examMode || deferMode) && !resultSent" size="md" block @click="deferMode ? confirmFinishDefer() : confirmFinishExam()">{{ deferMode ? '提交看解析' : '交卷' }}</kg-button>
        </kg-card>
        <kg-card v-if="!examMode" class="side-card side-ai-card">
          <practice-side-ai
            variant="card"
            :question="cur"
            :question-key="sideAiKey"
            :module-name="sideAiModName"
            :revealed="sideAiRevealed"
            :picked="beiMode ? '' : picked"
            :bei-mode="beiMode"
            :offline="offline"
            :messages="curSideAiMessages"
            :draft="curSideAiDraft"
            :can-deep-explain="!!(cur && !cur._sz)"
            @update:draft="updateSideAiDraft"
            @send="sendSideAi"
            @stop="stopSideAi()"
            @retry="retrySideAi"
            @clear="clearSideAiThread()"
            @deep-explain="deepExplain"
          />
        </kg-card>
        <kg-card class="side-card side-kbd-card">
          <view class="side-h">
            <view class="side-kbd-trig" role="button" :aria-expanded="kbdExpanded ? 'true' : 'false'" @click="toggleKbdCard">
              <text class="side-t">键盘快捷键</text>
              <l-icon class="side-kbd-ico" :class="{ 'is-open': kbdExpanded }" name="chevron-down" :size="16" tone="muted" />
            </view>
            <kg-button variant="text" size="sm" @click="kbdOpen = true">自定义</kg-button>
          </view>
          <template v-if="kbdExpanded">
            <view class="kbd-row"><text class="kbd">{{ kbdLbl(shortcutMap.optA) }}</text><text class="kbd">{{ kbdLbl(shortcutMap.optB) }}</text><text class="kbd">{{ kbdLbl(shortcutMap.optC) }}</text><text class="kbd">{{ kbdLbl(shortcutMap.optD) }}</text><text class="kbd-d">选择答案</text></view>
            <view class="kbd-row"><text class="kbd">{{ kbdLbl(shortcutMap.confirm) }}</text><text class="kbd-d">下一题</text></view>
            <view class="kbd-row"><text class="kbd">{{ kbdLbl(shortcutMap.prev) }}</text><text class="kbd">{{ kbdLbl(shortcutMap.next) }}</text><text class="kbd-d">上一题 / 下一题</text></view>
            <view class="kbd-row"><text class="kbd">{{ kbdLbl(shortcutMap.scratch) }}</text><text class="kbd-d">草稿本（透明勾画）</text></view>
            <view class="kbd-row"><text class="kbd">{{ kbdLbl(shortcutMap.exclude) }}</text><text class="kbd-d">已会（排除此题）</text></view>
          </template>
        </kg-card>
      </template>
      <!-- #endif -->
    </kg-two-col>

    <!-- 结算段（T4） -->
    <kg-two-col v-if="session && !cur" tablet>
      <template #main>
        <kg-hero-card
          v-if="!beiMode"
          :label="paperFinish().isPaper ? paperFinish().big + ' · ' + paperFinish().title : paperFinish().big"
          :value="Math.round((right / (items.length || 1)) * 100)"
          unit="%"
          :progress="Math.round((right / (items.length || 1)) * 100)"
        >
          <text class="hero-s num">答对 {{ right }}/{{ items.length }} · 最高连对 {{ bestStreak }} 题<template v-if="autoSaved">，错题已自动加入错题本</template></text>
          <text v-if="percentile != null" class="hero-s">{{ percentileLine(percentile) }}</text>
        </kg-hero-card>
        <kg-hero-card v-else label="本组背完" :value="items.length" unit="题">
          <text class="hero-s">已浏览 {{ items.length }} 道题的答案与解析</text>
        </kg-hero-card>

        <kg-banner
          v-if="!beiMode && unlockedBadge"
          class="sec"
          tone="ok"
          icon="medal"
          :text="`连续打卡 ${unlockedBadge.streak} 天，解锁 ${unlockedBadge.days} 天打卡徽章`"
          action-text="生成海报"
          @action="goBadgePoster"
          @close="unlockedBadge = null"
        />

        <kg-stat-row v-if="!beiMode" class="sec" :items="doneStats" />

        <kg-banner
          v-if="!beiMode && dailyStats"
          class="sec"
          tone="info"
          icon="users"
          :closable="false"
          :text="dailyStatsText"
        />
        <kg-card v-if="!beiMode && dailyStats && dailyBoard.length" class="sec">
          <view class="sec-h">
            <text class="sec-t">今日排行榜</text>
            <text v-if="dailyStats.my_rank" class="sec-r num">我的名次：第 {{ dailyStats.my_rank }} 名</text>
          </view>
          <view v-for="r in dailyBoard.slice(0, 10)" :key="r.rank" class="dsb-row">
            <kg-tag :tone="r.rank <= 3 ? 'warn' : 'neutral'">{{ r.rank }}</kg-tag>
            <text class="dsb-name">{{ r.name }}</text>
            <text class="dsb-score num">答对 {{ r.right }}/{{ r.total }}<template v-if="r.secs"> · {{ fmtSecs(r.secs) }}</template></text>
          </view>
        </kg-card>
        <kg-banner
          v-if="!beiMode && dailyErr"
          class="sec"
          tone="warn"
          :closable="false"
          text="今日全站同题 · 成绩上传失败（回首页也会自动补传）"
          action-text="重试"
          @action="retryDailySubmit"
        />

        <kg-card v-if="!beiMode && redoReport" class="sec">
          <text class="sec-t">错题重练效果</text>
          <kg-stat-row
            :items="[
              { label: '已纠正', value: redoReport.fixed, tone: 'ok' },
              { label: '仍错', value: redoReport.still, tone: 'bad' },
              { label: '达成掌握', value: redoReport.mastered, tone: 'brand' },
            ]"
          />
          <text class="sec-tip">答对的已推进复习计划<template v-if="redoReport.still">；仍错的已重置复习，已回到今日待复习</template></text>
          <kg-button variant="text" size="sm" @click="goReview">回错题本查看</kg-button>
        </kg-card>
        <kg-card v-else-if="!beiMode && fixReport" class="sec" clickable chevron @click="goReview">
          <text class="fr-t">{{ fixReportText(fixReport) }}</text>
        </kg-card>

        <kg-card v-if="!beiMode && !examMode && weakSpots.length" class="sec">
          <text class="sec-t">薄弱考点 · 趁热打铁</text>
          <view v-for="w in weakSpots" :key="w.key" class="wr-row">
            <view class="wr-l">
              <text class="wr-name">{{ w.name }}</text>
              <text class="wr-meta">本组错 {{ w.n }} 题</text>
            </view>
            <kg-button variant="ghost" size="sm" @click="reinforceWeak(w)">练同考点</kg-button>
          </view>
        </kg-card>

        <kg-card v-if="!beiMode && moduleBreakdown.length >= 2" class="sec">
          <text class="sec-t">分模块正确率</text>
          <view v-for="b in moduleBreakdown" :key="b.mod" class="mb-row">
            <text class="mb-name">{{ modName(b.mod) }}</text>
            <kg-progress :value="b.pct" :module="b.mod" class="mb-bar" :aria-label="modName(b.mod) + '正确率'" />
            <text class="mb-pct num">{{ b.right }}/{{ b.n }} · {{ b.pct }}%</text>
          </view>
        </kg-card>

        <kg-card v-if="!beiMode" class="sec answers-card">
          <text class="sec-t">逐题回顾</text>
          <view class="acard-grid">
            <view
              v-for="(q, i) in items"
              :key="i"
              class="acard-n num"
              :class="!q._picked ? 'skip' : isAnswerRight(q._picked, q.answer) ? 'ok' : 'bad'"
              role="button"
              :aria-label="'第 ' + (i + 1) + ' 题'"
              @click="jumpTo(i)"
            >{{ i + 1 }}</view>
          </view>
          <text class="sec-tip">点题号可回看题目与解析<template v-if="items.some(q => !q._picked)">（灰色为未作答）</template></text>
        </kg-card>

        <kg-card v-if="!beiMode && dueReview" class="sec" clickable chevron @click="goReview">
          <text class="nudge-t">今日还有 {{ dueReview }} 题到期待复习</text>
          <text class="nudge-s">趁热打铁，按遗忘曲线巩固一遍</text>
        </kg-card>
        <kg-banner
          v-if="!beiMode && loginNudgeN"
          class="sec"
          tone="info"
          icon="cloud"
          :text="'已累计刷 ' + loginNudgeN + ' 题 · 登录保进度：错题本、做题记录云同步，换设备/清缓存不丢'"
          action-text="去登录"
          @action="loginNudgeGo"
          @close="dismissLoginNudge"
        />
        <!-- #ifdef H5 -->
        <kg-banner
          v-if="!beiMode && pushNudge"
          class="sec"
          tone="info"
          icon="bell"
          :text="pushNudgeDone ? '已开启每日一练提醒 · 明早 8 点推送今日全站同题' : (dailyStats && dailyStats.streak >= 2 ? '别断了连续 ' + dailyStats.streak + ' 天 · ' : '') + '开启每日一练提醒：明早 8 点推送全站同题 10 题，关闭页面也能收到'"
          :action-text="pushNudgeDone ? '' : '开启'"
          :closable="!pushNudgeDone"
          @action="pushNudgeGo"
          @close="dismissPushNudge"
        />
        <!-- #endif -->

        <view class="done-acts">
          <kg-button v-if="!beiMode" variant="ghost" size="lg" block icon="share-2" @click="shareResult">分享成绩</kg-button>
          <kg-button v-if="doneBar().secondaryAct !== 'quit'" variant="text" size="md" block @click="quit">{{ backLabel }}</kg-button>
        </view>

        <!-- 结算态固定底栏（小程序 doneBar 同口径）：主出路不再随长页沉到首屏之下 -->
        <kg-action-bar
          layout="actions"
          class="done-bar"
          :class="{ 'done-bar--long': doneBar().primaryAct === 'redo' }"
          :primary-text="doneBar().primary"
          :secondary-text="doneBar().secondary"
          @primary="doneAct(doneBar().primaryAct)"
          @secondary="doneAct(doneBar().secondaryAct)"
        />
      </template>
    </kg-two-col>

    <!-- 答题卡 -->
    <kg-sheet v-model="cardOpen" title="答题卡">
      <view class="acard-grid">
        <view
          v-for="(q, i) in items"
          :key="i"
          class="acard-n num"
          :class="acardClass(q, i)"
          role="button"
          :aria-label="'第 ' + (i + 1) + ' 题'"
          @click="jumpTo(i)"
        >{{ i + 1 }}</view>
      </view>
      <text class="acard-foot num">已答 {{ answeredCount }}/{{ items.length }}<template v-if="(!examMode && !deferMode) || resultSent"> · 正确 {{ right }}</template></text>
      <kg-button v-if="(examMode || deferMode) && !resultSent" size="lg" block @click="deferMode ? confirmFinishDefer() : confirmFinishExam()">{{ deferMode ? '提交看解析' : '交卷' }}</kg-button>
    </kg-sheet>

    <!-- 练习工具 -->
    <kg-sheet v-model="toolsOpen" title="练习工具">
      <view class="tool-row">
        <text class="tool-name">字号大小</text>
        <kg-chip-row size="sm" :options="[{ label: '小', value: 0 }, { label: '标准', value: 1 }, { label: '大', value: 2 }]" :model-value="fontLv" :scroll-to-selected="false" @update:model-value="setFontLv" />
      </view>
      <view v-if="!examMode" class="tool-row" @click="toggleDefer">
        <text class="tool-name">先做题后看解析（整组提交统一判分）</text>
        <kg-switch :model-value="deferMode" label="先做题后看解析" @click.stop @update:model-value="toggleDefer" />
      </view>
      <view v-if="!examMode && !deferMode" class="tool-row" @click="toggleBei">
        <text class="tool-name">背题模式</text>
        <kg-switch :model-value="beiMode" label="背题模式" @click.stop @update:model-value="toggleBei" />
      </view>
      <view v-if="!examMode && !deferMode" class="tool-row" @click="toggleAutoNext">
        <text class="tool-name">答对自动跳下一题</text>
        <kg-switch :model-value="autoNext" label="答对自动跳下一题" @click.stop @update:model-value="toggleAutoNext" />
      </view>
      <view v-if="!examMode && !beiMode" class="tool-row" @click="toggleTimed">
        <text class="tool-name">限时训练（按模块建议用时倒计时）</text>
        <kg-switch :model-value="timedMode" label="限时训练" @click.stop @update:model-value="toggleTimed" />
      </view>
      <view class="tool-row" @click="toggleSfx">
        <text class="tool-name">答题音效</text>
        <kg-switch :model-value="sfxOn" label="答题音效" @click.stop @update:model-value="toggleSfx" />
      </view>
      <view class="tool-row" @click="toggleVibrate">
        <text class="tool-name">答题震动反馈</text>
        <kg-switch :model-value="vibrateOn" label="答题震动反馈" @click.stop @update:model-value="toggleVibrate" />
      </view>
      <view v-if="!examMode && cur && cur.id && !cur._sz" class="tool-row" role="button" @click="toolsOpen = false; excludeCurrentQuestion()">
        <text class="tool-name">已会，排除此题</text>
        <text class="tool-val">不再抽到 ›</text>
      </view>
      <!-- #ifdef H5 -->
      <view class="tool-row" role="button" @click="toolsOpen = false; kbdOpen = true">
        <text class="tool-name">自定义快捷键</text>
        <text class="tool-val">{{ kbdLbl(shortcutMap.optA) }}–{{ kbdLbl(shortcutMap.optD) }} · {{ kbdLbl(shortcutMap.prev) }}/{{ kbdLbl(shortcutMap.next) }} ›</text>
      </view>
      <!-- #endif -->
    </kg-sheet>

    <!-- 交卷 / 提交看解析前确认未答题 -->
    <kg-confirm-sheet
      :model-value="!!finishSheet"
      :title="finishSheet === 'exam' ? '确认交卷？' : '确认提交看解析？'"
      :desc="finishSheetDesc"
      :confirm-text="finishSheet === 'exam' ? '确认交卷' : '确认提交'"
      cancel-text="继续作答"
      :danger="true"
      @update:model-value="(v) => { if (!v) finishSheet = ''; }"
      @confirm="onFinishConfirm"
    >
      <kg-button variant="text" size="sm" @click="jumpFirstUnanswered">直达第一道未答题 ›</kg-button>
    </kg-confirm-sheet>

    <!-- 中途退出：关层（X / Esc / Back / 遮罩）= 继续做题；两种离开都要显式点按，键盘 Esc 不再等于「结束本组」 -->
    <kg-sheet v-model="quitOpen" :title="quitSum ? quitSum.title : '退出练习'">
      <text class="quit-tip">保留后可从首页「有一组未做完的练习」继续；结束本组不保留进度（已答记录仍进错题本）</text>
      <template #footer>
        <view class="sheet-acts">
          <kg-button variant="primary" size="lg" block @click="quitPick(true)">保留进度并退出</kg-button>
          <kg-button variant="ghost" size="lg" block tone="bad" @click="quitPick(false)">结束本组并退出</kg-button>
          <kg-button variant="text" size="md" block @click="quitOpen = false">继续做题</kg-button>
        </view>
      </template>
    </kg-sheet>

    <!-- 继续上次练习：关层（X / Esc / Back / 遮罩）= 继续；「开新一组」会清本机 + 服务端进度，必须显式点按 -->
    <kg-sheet v-model="resumeOpen" :title="resumeAsk ? resumeAsk.title : '继续上次练习？'">
      <text class="quit-tip">{{ resumeAsk ? resumeAsk.tip : '' }}</text>
      <template #footer>
        <view class="sheet-acts">
          <kg-button variant="primary" size="lg" block @click="resumePick(true)">{{ resumeAsk ? resumeAsk.cont : '继续' }}</kg-button>
          <kg-button variant="ghost" size="lg" block tone="bad" @click="resumePick(false)">{{ resumeAsk ? resumeAsk.drop : '不用了' }}</kg-button>
        </view>
      </template>
    </kg-sheet>

    <!-- 题目纠错 -->
    <kg-sheet v-model="reportOpen" title="题目纠错">
      <view class="rp-types" role="group" aria-label="问题类型">
        <view
          v-for="t in reportTypes"
          :key="t"
          class="rz"
          :class="{ on: reportType === t }"
          role="button"
          :aria-pressed="reportType === t ? 'true' : 'false'"
          @click="reportType = t"
        >{{ t }}</view>
      </view>
      <textarea
        v-model="reportDetail"
        class="rp-detail"
        placeholder="补充说明（选填，500 字以内）"
        :maxlength="500"
      />
      <kg-button size="lg" block :disabled="!reportType || reportBusy" :loading="reportBusy" @click="submitReport">提交纠错</kg-button>
    </kg-sheet>

    <!-- 移动端 AI 助教抽屉（与桌面侧栏共享同一组件与会话状态） -->
    <kg-sheet v-model="sideAiOpen" title="AI 助教">
      <practice-side-ai
        v-if="session && cur && !examMode"
        variant="sheet"
        :question="cur"
        :question-key="sideAiKey"
        :module-name="sideAiModName"
        :revealed="sideAiRevealed"
        :picked="beiMode ? '' : picked"
        :bei-mode="beiMode"
        :offline="offline"
        :messages="curSideAiMessages"
        :draft="curSideAiDraft"
        :can-deep-explain="!!(cur && !cur._sz)"
        @update:draft="updateSideAiDraft"
        @send="sendSideAi"
        @stop="stopSideAi()"
        @retry="retrySideAi"
        @clear="clearSideAiThread()"
        @deep-explain="sideAiOpen = false; deepExplain()"
      />
    </kg-sheet>

    <!-- #ifdef H5 -->
    <view
      v-if="sideAiSelPill && session && cur && !examMode && !offline"
      class="sai-sel-pill"
      :style="{ left: sideAiSelPill.left + 'px', top: sideAiSelPill.top + 'px' }"
      role="button"
      :aria-label="'问 AI：' + sideAiSelPill.term"
      @mousedown.prevent
      @click.stop="askSelectedTerm"
    >
      <l-icon name="sparkles" :size="14" tone="on-brand" />
      <text class="sai-sel-pill__t">问 AI「{{ sideAiSelPill.term.length > 10 ? sideAiSelPill.term.slice(0, 10) + '…' : sideAiSelPill.term }}」</text>
    </view>
    <q-scratchpad
      v-if="session && cur && (scratchOpen || scratchEverOpen)"
      ref="scratchpad"
      v-model="scratchOpen"
      :question-key="scratchKey"
      :blocked="scratchBlocked"
      storage-key="kgScratch:practice"
      @stroke-change="onScratchChange"
    />
    <kg-shortcut-sheet v-if="kbdOpen || kbdEverOpen" v-model="kbdOpen" :shortcuts="shortcutMap" @change="onShortcutChange" />
    <!-- #endif -->
    <kg-undo-bar />
  </view>
</template>

<script>
import { request, BASE_URL, anonUid, removeFav, setFav, getAuthUser, trackEvent, excludeQuestion, unexcludeQuestion, fetchQuestionVariants } from '../../api/api.js';
import { toastOk, toastInfo, showUndoToast } from '../../utils/toast.js';
import { markFavLocalOnly } from '../../exam/exam-fav.js';
import { syncCloudFavs } from '../../fav/fav-sync.js';
import { enqueueAnswers, enqueueMistake, drawOffline, flushOfflineQueue, loadUidPStats, saveUidPStats } from '../../services/offline.js';
import { md } from '../../utils/md.js';
import { normAnswerLetters } from '../../review/review-opts.js';
import { clearPersistedScratch } from '../../utils/scratchpad.js';
import { installWakeOnPen, readScratchPrefs } from '../../utils/scratchpad-input.js';
import { dayKey, loadSzDaily } from '../../home/checkin.js';
import { dailySetLine, percentileLine } from '../../exam/exam-copy.js';
import { splitMaterial } from '../../utils/material.js';
import { normFontLv } from '../../services/font-size.js';
import { MODULES, moduleLabel } from '../../utils/module-meta.js';
import { findAskSid } from '../../ask/ask-link.js';
// #ifdef H5
import { requestNotificationPermission } from '../../services/reminder.js';
import { announce } from '../../a11y/a11y-live.js';
import { pickAnnounceText } from '../../a11y/live-policy.js';
import { hapticNative, registerNativeBackHandler } from '../../services/native.js';
// #endif
import { dailyOps } from '../../practice/daily-ops.js';
import { sessionOps } from '../../practice/session-ops.js';
import { paperOps } from '../../practice/paper-ops.js';
import { launchOps } from '../../practice/launch-ops.js';
import { feedbackOps } from '../../practice/feedback-ops.js';
import { sideAiOps } from '../../practice/side-ai-ops.js';
import { isPracticeAiRevealed, practiceAiQuestionKey, extractSelectionTerm } from '../../practice/side-ai.js';
import { paperFinishState, paperWrongItems, wrongRetryPlan, doneBarPlan } from '../../exam/paper-continue.js';
import { adoptServerDailyGoal } from '../../home/daily-goal.js';
import { adoptServerPracticePrefs } from '../../practice/practice-prefs.js';
import { qDifficulty } from '../../utils/q-stat.js';
import { toggleExcl, pickWithExcl, exclVisible } from '../../exam/exam-excl.js';
import { patchPendingMistake, unlinkedWrongItems, relinkMistakeIds } from '../../practice/practice-progress.js';
import { weakSpots as buildWeakSpots } from '../../practice/weak-spots.js';
import { isExplanationCovered } from '../../practice/exp-dup.js';
import { reviewedMasteredCount, fixReportText } from '../../review/review-advance.js';
import { leadQidOf, leadPickOf, mergeLead, leadHintText } from '../../practice/leadq.js';
import { allAnswered, quitSummary } from '../../practice/quit-summary.js';
import { resumeDismissAction } from '../../ask/resume-ask.js';
import { questionImages, optionImages, sanitizeTuDisplay, preloadQuestionImages } from '../../utils/q-imgs.js';
import { backLabel } from '../../utils/back-label.js';
import { practiceNavTitle, practicePageOnTop } from '../../practice/practice-title.js';
import { loadShortcuts, matchShortcut, formatKeyLabel } from '../../services/shortcuts.js';
import { createSwipeTracker } from '../../utils/swipe-nav.js';
import { removeSessionItem, restoreSessionItem } from '../../practice/exclude-item.js';
import { isNudgeCoolingDown } from '../../practice/nudge-policy.js';


function loadPStats() {
  return loadUidPStats(anonUid());
}
function savePStats(s) {
  saveUidPStats(anonUid(), s);
}

export default {
  data() {
    return {
      askSeenTick: 0,
      session: false,
      loadState: '',
      loadSecs: 0,
      loadFailMsg: '',
      offline: false,
      leadHint: '',
      items: [],
      idx: 0,
      picked: '',
      multiSel: [],
      right: 0,
      lastModule: null,
      lastSubmodule: null,
      reportOpen: false,
      reportType: '',
      reportDetail: '',
      reportBusy: false,
      reportTypes: ['答案错误', '解析错误', '题干或选项错字', '图片缺失', '分类错误', '重复题', '其他'],
      streak: 0,
      bestStreak: 0,
      autoSaved: false,
      dueReview: 0,
      resultSent: false,
      percentile: null,
      dailyStats: null,
      dailyErr: false,
      dailyBoard: [],
      redoReport: null,
      fixReport: null,
      backLabel: '返回首页',
      examMode: false,
      examLeft: 0,
      examTimer: null,
      pstats: { byModule: {}, days: {} },
      loginNudgeOff: true,
      pushNudge: false,
      pushNudgeDone: false,
      autoTimer: null,
      cardOpen: false,
      toolsOpen: false,
      quitOpen: false,
      quitSum: null,
      resumeOpen: false,
      resumeAsk: null,
      qsecs: 0,
      qTimer: null,
      fontLv: normFontLv(uni.getStorageSync('fontLv')),
      sfxOn: uni.getStorageSync('sfxOff') ? false : true,
      vibrateOn: uni.getStorageSync('vibrateOff') ? false : true,
      beiMode: false,
      timedMode: uni.getStorageSync('timedMode') ? true : false,
      deferMode: uni.getStorageSync('deferMode') ? true : false,
      favs: uni.getStorageSync('favQuestions') || [],
      autoNext: uni.getStorageSync('autoNextOff') ? false : true,
      daily: uni.getStorageSync('dailyPlan') || { days: {} },
      szDaily: loadSzDaily(anonUid()),
      realMode: uni.getStorageSync('realMode') ? true : false,
      realYear: uni.getStorageSync('realYear') || null,
      realRegion: uni.getStorageSync('realRegion') || null,
      groupSize: uni.getStorageSync('groupSize') || 10,
      excludeSz: uni.getStorageSync('excludeShuzituili') ? true : false,
      dailyGoal: uni.getStorageSync('dailyGoal') || 20,
      hsRated: {},
      matOpen: {},
      REASONS: ['粗心大意', '概念不清', '方法不会', '纯蒙的'],
      navDir: 'fade',
      qAnimSeq: 0,
      favPop: false,
      unlockedBadge: null,
      finishSheet: '',
      exclHintDone: !!uni.getStorageSync('exclHintDone'),
      scratchOpen: false,
      scratchEverOpen: false,
      pageActive: true,
      draftMap: {},
      kbdOpen: false,
      kbdEverOpen: false,
      kbdExpanded: !!uni.getStorageSync('practiceKbdOpen'),
      shortcutMap: loadShortcuts(),
      variantLoading: false,
      sideAiOpen: false,
      sideAiThreads: {},
      sideAiDrafts: {},
      sideAiSelPill: null,
    };
  },
  computed: {
    qAnimKey() {
      return `${this.idx}-${this.qAnimSeq}`;
    },
    qEnterClass() {
      return this.navDir === 'next' ? 'kg-q-enter-next' : this.navDir === 'prev' ? 'kg-q-enter-prev' : 'kg-q-enter-fade';
    },
    finishSheetDesc() {
      const left = this.items.filter((q) => !q._picked).length;
      const done = this.items.length - left;
      return `已答 ${done}/${this.items.length} 题，还有 ${left} 题未作答，未答题按不得分处理。`;
    },
    isMulti() {
      if (!this.cur) return false;
      if (this.cur.question_type === '多选题') return true;
      const norm = normAnswerLetters(this.cur.answer);
      if (norm) return norm.length > 1;
      return typeof this.cur.answer === 'string' && this.cur.answer.trim().length > 1;
    },
    curAskSeen() {
      void this.askSeenTick;
      return findAskSid(uni.getStorageSync('askSessions'), uni.getStorageSync('askCurSession'), this.cur && !this.cur._sz && this.cur.id);
    },
    moduleBreakdown() {
      const map = {};
      for (const q of this.items) {
        const m = q.module || 'other';
        if (!map[m]) map[m] = { mod: m, n: 0, right: 0 };
        map[m].n++;
        if (this.isAnswerRight(q._picked, q.answer)) map[m].right++;
      }
      const order = ['changshi', 'yanyu', 'shuliang', 'panduan', 'ziliao'];
      return Object.values(map)
        .map((b) => ({ ...b, pct: Math.round((b.right / b.n) * 100) }))
        .sort((a, b) => order.indexOf(a.mod) - order.indexOf(b.mod));
    },
    kpChain() {
      const q = this.cur;
      if (!q) return '';
      const parts = [this.modName(q.module)];
      if (q.submodule) parts.push(q.submodule);
      if (q.question_type) {
        const kp = q.question_type.replace(/^.+-/, '');
        if (kp && kp !== q.submodule) parts.push(kp);
      }
      return parts.filter(Boolean).join(' › ');
    },
    matInfo() {
      const q = this.cur;
      if (!q || q.module !== 'ziliao') return null;
      return splitMaterial(q.question, q.material_hash);
    },
    qSegs() {
      const q = this.cur;
      if (!q || (!this.picked && !this.beiMode) || this.examMode || (this.deferMode && !this.resultSent)) return null;
      const src = [q.hs_explanation, q.explanation, q.xp_explanation].filter(Boolean).join('\n');
      if (!src) return null;
      const toks = new Set();
      for (const m of src.match(/\d[\d.,]*[%％万亿倍]?/g) || []) {
        if (m.replace(/[.,]/g, '').length >= 2 && q.question.includes(m)) toks.add(m);
      }
      const CONJ = ['但是', '然而', '因此', '所以', '总之', '可见', '也就是说', '实际上', '换句话说', '不仅', '而且', '否则', '如果', '只有', '除非'];
      for (const c of CONJ) {
        if (src.includes(c) && q.question.includes(c)) toks.add(c);
      }
      if (!toks.size) return null;
      const list = [...toks].sort((a, b) => b.length - a.length).slice(0, 20);
      const text = q.question;
      const isD = (ch) => ch >= '0' && ch <= '9';
      const ivs = [];
      for (const t of list) {
        let p = 0;
        while ((p = text.indexOf(t, p)) !== -1) {
          const pre = text[p - 1];
          const post = text[p + t.length];
          if (!(isD(t[0]) && ((pre && isD(pre)) || (post && (isD(post) || post === '.')))) &&
              !ivs.some((v) => p < v[1] && p + t.length > v[0])) {
            ivs.push([p, p + t.length]);
          }
          p += t.length;
        }
      }
      if (!ivs.length) return null;
      ivs.sort((a, b) => a[0] - b[0]);
      const segs = [];
      let last = 0;
      for (const [s, e] of ivs) {
        if (s > last) segs.push({ t: text.slice(last, s), hl: false });
        segs.push({ t: text.slice(s, e), hl: true });
        last = e;
      }
      if (last < text.length) segs.push({ t: text.slice(last), hl: false });
      return segs;
    },
    targetSecs() {
      const t = { changshi: 40, yanyu: 50, shuliang: 90, panduan: 60, ziliao: 80 };
      return (this.cur && t[this.cur.module]) || 60;
    },
    cur() {
      return this.items[this.idx] || null;
    },
    scratchKey() {
      if (!this.cur) return 'none';
      return this.cur.id ? `q:${this.cur.id}` : `idx:${this.idx}`;
    },
    curHasDraft() {
      return !!this.draftMap[this.scratchKey];
    },
    scratchBlocked() {
      return !!(
        !this.pageActive ||
        this.cardOpen ||
        this.toolsOpen ||
        this.quitOpen ||
        this.resumeOpen ||
        this.reportOpen ||
        this.sideAiOpen ||
        this.kbdOpen ||
        this.finishSheet
      );
    },
    sideAiKey() {
      return practiceAiQuestionKey(this.cur, this.idx);
    },
    sideAiRevealed() {
      return isPracticeAiRevealed({
        examMode: this.examMode,
        deferMode: this.deferMode,
        resultSent: this.resultSent,
        beiMode: this.beiMode,
        picked: this.picked,
      });
    },
    sideAiModName() {
      return this.cur ? this.modName(this.cur.module) : '';
    },
    curSideAiMessages() {
      return (this.sideAiThreads && this.sideAiThreads[this.sideAiKey]) || [];
    },
    curSideAiDraft() {
      return (this.sideAiDrafts && this.sideAiDrafts[this.sideAiKey]) || '';
    },
    curHasSideAi() {
      return this.curSideAiMessages.length > 0;
    },
    itemsRef() {
      return this.items;
    },
    wrongCount() {
      return this.items.filter((q) => q._picked && !this.isAnswerRight(q._picked, q.answer)).length;
    },
    // 完成页登录引导：匿名重度用户（累计≥ 30 题）且未关闭过才显示，返回累计题数
    loginNudgeN() {
      if (this.loginNudgeOff) return 0;
      let n = 0;
      for (const s of Object.values(this.pstats.byModule || {})) n += s.done || 0;
      return n >= 30 ? n : 0;
    },
    // 完成页薄弱考点：本组错题按考点聚合、同名合并，错题数倒序取前 3
    weakSpots() {
      return buildWeakSpots(this.items, (m) => this.modName(m));
    },
    isFav() {
      if (!this.cur) return false;
      return this.favs.some((f) => f.question === this.cur.question);
    },
    dailyModule() {
      const mods = ['ziliao', 'shuliang', 'yanyu', 'panduan', 'changshi'];
      const key = dayKey();
      let h = 0;
      for (let i = 0; i < key.length; i++) h = (h * 31 + key.charCodeAt(i)) >>> 0;
      return mods[h % mods.length];
    },
    answeredCount() {
      return this.items.filter((q) => q._picked).length;
    },
    qCard() {
      const q = this.cur;
      const m = this.matInfo;
      return {
        id: q.id,
        module: q.module,
        tag3: q.submodule || this.lastSubmodule || '',
        stem: m ? m.stem : String(q.question || ''),
        material: m ? m.material : '',
        images: questionImages(q).map((p) => this.imgUrl(p)),
        difficulty: qDifficulty(q),
        difficultyLabel: q.difficulty_label || null,
        accuracy: q.correct_ratio,
        attemptCount: q.attempt_count,
        isReal: !!q.is_real,
        dueMix: !!q.due_mid,
        groupSeq: q.group_seq || 0,
        multiple: this.isMulti,
        lawStatus: q.law_status || '',
      };
    },
    optList() {
      const o = (this.cur && this.cur.options) || {};
      return Object.keys(o).map((k) => ({ key: k, text: String(o[k] == null ? '' : o[k]), images: optionImages(this.cur, k).map(this.imgUrl) }));
    },
    mainExplanation() {
      const q = this.cur;
      return String(q.hs_explanation || q.explanation || '');
    },
    anaStats() {
      const q = this.cur;
      return { attemptCount: q.attempt_count, accuracy: q.correct_ratio, mostWrong: q.most_wrong, avgSecs: q.avg_secs };
    },
    kpTags() {
      return this.kpChain ? this.kpChain.split(' › ') : [];
    },
    barPrimary() {
      const last = this.idx + 1 >= this.items.length;
      if (this.examMode) return { text: '交卷', disabled: false, go: () => this.confirmFinishExam() };
      if (this.deferMode && !this.resultSent) {
        // 整组作答模式：全答完或处于末题时主按钮是「提交看解析」，否则「下一题」
        if (last || this.answeredCount >= this.items.length) {
          return { text: '提交看解析', disabled: false, go: () => this.confirmFinishDefer() };
        }
        return { text: '下一题', disabled: false, go: () => this.next() };
      }
      if (!this.picked && !this.beiMode) return { text: '请选择答案', disabled: true, go: () => {} };
      return { text: last ? '完成' : '下一题', disabled: false, go: () => this.next() };
    },
    doneStats() {
      return [
        { label: '总用时', value: this.fmtSecs(this.totalSecs) },
        { label: '平均每题', value: this.avgSecs, unit: 's' },
        { label: '错题', value: this.wrongCount, tone: 'bad' },
      ];
    },
    dailyStatsText() {
      const d = this.dailyStats;
      if (!d) return '';
      let s = dailySetLine(d);
      if (d.streak >= 2) s += `，已连续参与 ${d.streak} 天`;
      return s;
    },
    totalSecs() {
      return this.items.reduce((a, q) => a + (q._secs || 0), 0);
    },
    avgSecs() {
      return this.items.length ? Math.round(this.totalSecs / this.items.length) : 0;
    },
    loadHint() {
      if (this.loadState !== 'loading') return '正在准备练习…';
      if (this.loadSecs < 3) return '出题中…';
      if (this.loadSecs < 10) return `题库首次加载稍慢，请稍候…（${this.loadSecs}秒）`;
      return `网络较慢，仍在努力加载…（${this.loadSecs}秒）`;
    },
  },
  onLoad(query) {
    const rawCnt = query && query.count ? parseInt(query.count, 10) : 0;
    const urlCount = rawCnt >= 1 && rawCnt <= 50 ? rawCnt : null;
    // SEO 题目页「做这道题」直链：/practice?qid=N[&tag3=xx][&module=xx]，该题领跑其后接同考点/模块题包
    const leadQid = leadQidOf(query);
    if (leadQid) {
      let tag3 = query.tag3 || null;
      let module = query.module || null;
      try {
        if (tag3) tag3 = decodeURIComponent(tag3);
        if (module) module = decodeURIComponent(module);
      } catch (e) {
        /* 保留原值 */
      }
      this._urlLaunch = { tag3, module, count: urlCount, qid: leadQid, pick: leadPickOf(query), source: query.source || 'seo_q' };
    } else if (query && query.tag3) {
      // SEO 详情页「在线练习此考点」直链：/practice?tag3=xx&module=xx 自动开练
      let tag3 = query.tag3;
      let module = query.module || null;
      try {
        tag3 = decodeURIComponent(tag3);
        if (module) module = decodeURIComponent(module);
      } catch (e) {
        /* 保留原值 */
      }
      this._urlLaunch = { tag3, module, count: urlCount, source: query.source || 'seo' };
    } else if (query && query.year && query.module) {
      // SEO 年份真题页直链：/practice?module=xx&real=1&year=xxxx 自动开练该年真题
      let module = query.module;
      try {
        module = decodeURIComponent(module);
      } catch (e) {
        /* 保留原值 */
      }
      this._urlLaunch = { module, count: urlCount, year: parseInt(query.year, 10) || null, source: query.source || 'seo' };
    } else if (query && query.daily) {
      // 每日一练直达深链（同题挑战分享/SEO 页 CTA），date 可选指向往期题组
      this._urlLaunch = { daily: true, date: query.date || '', src: query.src || 'link' };
    } else if (query && query.module) {
      // 仅带模块的深链（分享/外链直开）：直接开练该模块
      let module = query.module;
      try {
        module = decodeURIComponent(module);
      } catch (e) {
        /* 保留原值 */
      }
      this._urlLaunch = { module, count: urlCount, source: query.source || 'link' };
    }
  },
  onShow() {
    this.askSeenTick++;
    this.backLabel = backLabel(getCurrentPages());
    this._navTitle = '';
    this.syncNavTitle();
    this.pageActive = true;
    this.shortcutMap = loadShortcuts();
    // #ifdef H5
    if (!this._pkHandler && typeof window !== 'undefined') {
      this._pkHandler = (e) => this.onPKeydown(e);
      window.addEventListener('keydown', this._pkHandler);
    }
    this.bindSelectionAsk();
    this.bindPreWakePen();
    if (!this._unregNativeBack) {
      this._unregNativeBack = registerNativeBackHandler(() => {
        if (this.sideAiOpen) { this.sideAiOpen = false; return true; }
        if (this.scratchOpen) { this.scratchOpen = false; return true; }
        if (this.kbdOpen) { this.kbdOpen = false; return true; }
        if (this.reportOpen) { this.reportOpen = false; return true; }
        if (this.toolsOpen) { this.toolsOpen = false; return true; }
        if (this.cardOpen) { this.cardOpen = false; return true; }
        return false;
      });
    }
    // #endif
    this.pstats = loadPStats();
    this.loginNudgeOff =
      !!getAuthUser() ||
      !!uni.getStorageSync('loginNudgeDismissed') ||
      isNudgeCoolingDown(uni.getStorageSync('loginNudgeShownAt'));
    this.favs = uni.getStorageSync('favQuestions') || [];
    this.syncFavs();
    this.realMode = uni.getStorageSync('realMode') ? true : false;
    this.realYear = uni.getStorageSync('realYear') || null;
    this.realRegion = uni.getStorageSync('realRegion') || null;
    this.groupSize = uni.getStorageSync('groupSize') || 10;
    this.excludeSz = uni.getStorageSync('excludeShuzituili') ? true : false;
    this.dailyGoal = uni.getStorageSync('dailyGoal') || 20;
    this.syncDailyGoal();
    if (this._urlLaunch) {
      const q = this._urlLaunch;
      this._urlLaunch = null;
      if (q.daily) {
        this.startDaily(q.date, q.src);
        return;
      }
      this._leadQid = q.qid || null;
      this._leadPick = q.pick || null;
      this.start(q.module, null, q.count || null, false, q.year ? true : undefined, q.tag3, q.source, q.year);
      return;
    }
    const launch = uni.getStorageSync('practiceLaunch');
    if (launch && launch.kind) {
      uni.removeStorageSync('practiceLaunch');
      if (launch.kind === 'daily') {
        this.startDaily(launch.date, 'home');
        return;
      }
      if (launch.kind === 'shizheng') {
        this.startShizheng(launch.date);
        return;
      }
      if (launch.kind === 'szreview') {
        this.reviewShizheng();
        return;
      }
      if (launch.kind === 'paper') {
        this.startPaper({ source: launch.source, pid: launch.pid, title: launch.title || '真题卷' }, !!launch.untimed, launch.wrong === true);
        return;
      }
      if (launch.kind === 'reinforce') {
        this.startReinforce(launch);
        return;
      }
      if (launch.kind === 'variants' && Array.isArray(launch.items) && launch.items.length) {
        this.startVariantItems(launch.items, launch.module || null);
        return;
      }
      if (launch.kind === 'resume') {
        this.resumeNow();
        return;
      }
      if (launch.kind === 'start') {
        this.start(launch.module || null, launch.submodule || null, launch.count || null, !!launch.adaptive, launch.forceReal, launch.tag3 || null, launch.source || null);
        return;
      }
    }
    const redoSet = uni.getStorageSync('redoSet');
    const redoNote = uni.getStorageSync('redoNote');
    uni.removeStorageSync('redoNote');
    if (redoSet && redoSet.length) {
      uni.removeStorageSync('redoSet');
      this._redoItems = redoSet;
      if (this.beiMode) {
        this.beiMode = false;
        uni.setStorageSync('beiMode', '');
      }
      this.items = redoSet.map((q) => ({ ...q, _saved: false }));
      this.idx = 0;
      this.picked = '';
      this.multiSel = [];
      this.right = 0;
      this.streak = 0;
      this.bestStreak = 0;
      this.autoSaved = false;
      this.resultSent = false;
      this.percentile = null;
      this.lastModule = null;
      this.lastSubmodule = null;
      this._source = 'redo';
      this._ptitle = null;
      this._reinforce = null;
      this.session = true;
      this.startQTimer();
      this.saveSession();
      if (redoNote) uni.showToast({ title: '错题重练开始 · ' + redoNote, icon: 'none', duration: 3500 });
      else uni.showToast({ title: '错题重练开始', icon: 'none' });
      return;
    }
    const preset = uni.getStorageSync('practicePreset');
    if (preset && preset.module) {
      uni.removeStorageSync('practicePreset');
      this.start(preset.module, preset.submodule || null, preset.count || 10, preset.adaptive, undefined, preset.tag3 || null, preset.source || null);
      return;
    }
    const pm = uni.getStorageSync('practiceModule');
    if (pm) {
      uni.removeStorageSync('practiceModule');
      this.start(pm);
      return;
    }
    if (this.session && this.cur && !this.revealed) {
      this.startQTimer();
    } else if (!this.session && !this.tryResume()) {
      // 裸直达路由（无任何启动参数）：直接按上次模块开练，避免停留在无反馈的准备页
      this.start(uni.getStorageSync('lastModule') || null, null, null, false, undefined, null, 'direct');
    }
  },
  onHide() {
    this.pageActive = false;
    if (this.autoTimer) { clearTimeout(this.autoTimer); this.autoTimer = null; }
    if (this._advTimer) { clearTimeout(this._advTimer); this._advTimer = null; }
    if (this._favPopT) { clearTimeout(this._favPopT); this._favPopT = null; }
    if (this._loadTick) { clearInterval(this._loadTick); this._loadTick = null; }
    this.stopQTimer();
    // #ifdef H5
    this.unbindSelectionAsk();
    this.unbindPreWakePen();
    if (this._pkHandler && typeof window !== 'undefined') {
      window.removeEventListener('keydown', this._pkHandler);
      this._pkHandler = null;
    }
    if (this._unregNativeBack) {
      this._unregNativeBack();
      this._unregNativeBack = null;
    }
    // #endif
  },
  onUnload() {
    // 顶栏/浏览器返回不经 quit()：全部答完就视同完成
    this.finalizeIfAnswered();
    this.resetSideAi();
    if (this.autoTimer) { clearTimeout(this.autoTimer); this.autoTimer = null; }
    if (this._advTimer) { clearTimeout(this._advTimer); this._advTimer = null; }
    if (this._favPopT) { clearTimeout(this._favPopT); this._favPopT = null; }
    if (this._loadTick) { clearInterval(this._loadTick); this._loadTick = null; }
    if (this.examTimer) { clearInterval(this.examTimer); this.examTimer = null; }
    if (this._ppTimer) { clearTimeout(this._ppTimer); this._ppTimer = null; }
    this.stopQTimer();
    if (this._actx && typeof this._actx.close === 'function') {
      try { this._actx.close(); } catch (e) { /* ignore */ }
      this._actx = null;
    }
    // #ifdef H5
    this.unbindSelectionAsk();
    this.unbindPreWakePen();
    if (this._pkHandler && typeof window !== 'undefined') {
      window.removeEventListener('keydown', this._pkHandler);
      this._pkHandler = null;
    }
    if (this._unregNativeBack) {
      this._unregNativeBack();
      this._unregNativeBack = null;
    }
    // #endif
    if (this._preloadTimer) {
      clearTimeout(this._preloadTimer);
      this._preloadTimer = null;
    }
  },
  watch: {
    items: [
      // 领跑题提示只属于赋 items 那一次会话：同页开下一场（练同考点 / 重练 / 每日一练 / 恢复）即清，start() 在赋 items 后再写本场的
      { handler() { this.leadHint = ''; }, flush: 'sync' },
      function () {
        this.matOpen = {};
        // 会话来源（_reinforce/_daily/_source/lastModule）不是响应式，完成页内开下一场 session 不翻转，题包落地时重算标题
        this.syncNavTitle();
      },
    ],
    // 保持 watch.items 原始结构不变以兼容 R578 源锁，通过 itemsRef 独立感知新题组替换并重置侧边 AI 会话
    itemsRef: {
      handler() {
        if (this._keepSideAiOnce) {
          this._keepSideAiOnce = false;
        } else {
          this.resetSideAi();
        }
      },
      flush: 'sync',
    },
    session() {
      this.syncNavTitle();
    },
    idx() {
      this.multiSel = [];
      this.sideAiSelPill = null;
    },
    resumeOpen(v) {
      if (!v && resumeDismissAction(this._resumeAct) === 'cont') this.resumePick(true);
    },
    scratchOpen(v) {
      if (v) {
        this.scratchEverOpen = true;
        this.sideAiSelPill = null;
        // #ifdef H5
        if (!this._wakePending) this.unbindPreWakePen();
        // #endif
      }
    },
    kbdOpen(v) {
      if (v) this.kbdEverOpen = true;
    },
    cur: {
      handler(v) {
        if (!v) {
          this.scratchOpen = false;
          this.draftMap = {};
          this.sideAiOpen = false;
          this.sideAiSelPill = null;
          this.abortAllSideAiStreams();
        } else {
          const na = normAnswerLetters(v.answer);
          if (na && v.answer !== na) v.answer = na;
          if (v._picked) {
            const np = normAnswerLetters(v._picked);
            if (np && v._picked !== np) v._picked = np;
          }
          this.schedulePreloadImages();
        }
      },
      flush: 'sync',
      immediate: true,
    },
  },
  methods: {
    ...dailyOps,
    ...sessionOps,
    ...paperOps,
    ...launchOps,
    ...feedbackOps,
    ...sideAiOps,
    percentileLine,
    exclVisible,
    isExplanationCovered,
    openSideAi() {
      if (this.examMode) return;
      this.sideAiSelPill = null;
      this.sideAiOpen = true;
      trackEvent('practice_ai_open', (this.cur && this.cur.module) || '', this.sideAiRevealed ? 'revealed' : 'concept');
    },
    toggleKbdCard() {
      this.kbdExpanded = !this.kbdExpanded;
      uni.setStorageSync('practiceKbdOpen', this.kbdExpanded ? '1' : '');
    },
    // #ifdef H5
    bindSelectionAsk() {
      if (typeof window === 'undefined' || typeof document === 'undefined' || this._selMouseUp) return;
      const isFine = window.matchMedia && window.matchMedia('(hover: hover) and (pointer: fine)').matches;
      if (!isFine) return;
      this._selMouseUp = () => this.scheduleSelectionPill();
      this._selChange = () => {
        const sel = window.getSelection && window.getSelection();
        if (!sel || sel.isCollapsed || !String(sel).trim()) this.sideAiSelPill = null;
      };
      this._selDismiss = (e) => {
        if (e && e.target && e.target.closest && e.target.closest('.sai-sel-pill')) return;
        this.sideAiSelPill = null;
      };
      document.addEventListener('mouseup', this._selMouseUp);
      document.addEventListener('selectionchange', this._selChange);
      window.addEventListener('scroll', this._selDismiss, { passive: true, capture: true });
      document.addEventListener('mousedown', this._selDismiss);
    },
    unbindSelectionAsk() {
      if (this._selTimer) { clearTimeout(this._selTimer); this._selTimer = null; }
      if (typeof document !== 'undefined') {
        if (this._selMouseUp) document.removeEventListener('mouseup', this._selMouseUp);
        if (this._selChange) document.removeEventListener('selectionchange', this._selChange);
        if (this._selDismiss) document.removeEventListener('mousedown', this._selDismiss);
      }
      if (typeof window !== 'undefined' && this._selDismiss) {
        window.removeEventListener('scroll', this._selDismiss, true);
      }
      this._selMouseUp = null;
      this._selChange = null;
      this._selDismiss = null;
      this.sideAiSelPill = null;
    },
    bindPreWakePen() {
      if (this.scratchEverOpen || this._unregPreWakePen || typeof window === 'undefined') return;
      this._unregPreWakePen = installWakeOnPen({
        win: window,
        isBlocked: () => !this.session || !this.cur || this.scratchBlocked,
        isWakeEnabled: () => readScratchPrefs().wakeOnPen,
        onWakeStroke: (buf) => {
          this._wakePending = true;
          this.scratchEverOpen = true;
          this.scratchOpen = true;
          this.sideAiSelPill = null;
          this.$nextTick(() => {
            this._wakePending = false;
            this.unbindPreWakePen();
            if (this.$refs.scratchpad && typeof this.$refs.scratchpad.adoptWakeStroke === 'function') {
              this.$refs.scratchpad.adoptWakeStroke(buf);
            }
          });
        },
      });
    },
    unbindPreWakePen() {
      if (this._unregPreWakePen) {
        this._unregPreWakePen();
        this._unregPreWakePen = null;
      }
    },
    scheduleSelectionPill() {
      if (this._selTimer) clearTimeout(this._selTimer);
      this._selTimer = setTimeout(() => {
        this._selTimer = null;
        this.updateSelectionPill();
      }, 60);
    },
    updateSelectionPill() {
      if (typeof window === 'undefined' || !this.session || !this.cur || this.examMode || this.offline) {
        this.sideAiSelPill = null;
        return;
      }
      if (this.scratchOpen || this.cardOpen || this.toolsOpen || this.reportOpen || this.quitOpen || this.resumeOpen || this.kbdOpen || this.sideAiOpen) {
        this.sideAiSelPill = null;
        return;
      }
      const sel = window.getSelection && window.getSelection();
      if (!sel || sel.isCollapsed || !sel.rangeCount) {
        this.sideAiSelPill = null;
        return;
      }
      const range = sel.getRangeAt(0);
      const node = range.commonAncestorContainer;
      const host = node && node.nodeType === 1 ? node : node && node.parentElement;
      if (!host || !host.closest || !host.closest('.kg-q, .kg-ana, .xp-card, .side-mat')) {
        this.sideAiSelPill = null;
        return;
      }
      if (host.closest('.side-ai-card, .sai-sel-pill, input, textarea')) {
        this.sideAiSelPill = null;
        return;
      }
      const parsed = extractSelectionTerm(sel.toString());
      if (!parsed) {
        this.sideAiSelPill = null;
        return;
      }
      const rect = range.getBoundingClientRect();
      if (!rect || (!rect.width && !rect.height)) {
        this.sideAiSelPill = null;
        return;
      }
      const left = Math.max(96, Math.min(window.innerWidth - 96, rect.left + rect.width / 2));
      const top = rect.top > 56 ? rect.top - 44 : Math.min(window.innerHeight - 52, rect.bottom + 8);
      this.sideAiSelPill = {
        term: parsed.term,
        query: parsed.query,
        left: Math.round(left),
        top: Math.round(top),
      };
    },
    askSelectedTerm() {
      const pill = this.sideAiSelPill;
      if (!pill || this.examMode || this.offline || !this.cur) return;
      this.sideAiSelPill = null;
      try {
        const sel = window.getSelection && window.getSelection();
        if (sel && sel.removeAllRanges) sel.removeAllRanges();
      } catch (e) { /* ignore */ }
      trackEvent('practice_ai_select', this.cur.module || '', this.sideAiRevealed ? 'revealed' : 'concept');
      if (typeof window !== 'undefined' && window.innerWidth < 900) {
        this.sideAiOpen = true;
      }
      this.sendSideAi(pill.query, 'select');
    },
    // #endif
    renderAuxMd(text) {
      return md(sanitizeTuDisplay(text || ''));
    },
    isAnswerRight(picked, answer) {
      if (!picked) return false;
      const p = normAnswerLetters(picked);
      const a = normAnswerLetters(answer);
      return a ? p === a : picked === answer;
    },
    startVariantItems(list, mod) {
      if (this.autoTimer) { clearTimeout(this.autoTimer); this.autoTimer = null; }
      if (this._advTimer) { clearTimeout(this._advTimer); this._advTimer = null; }
      if (this.beiMode) {
        this.beiMode = false;
        uni.setStorageSync('beiMode', '');
      }
      this._redoItems = null;
      this._daily = false;
      this._dailyDate = '';
      this._dailyPast = false;
      this._shizheng = false;
      this._szDate = '';
      this._szPast = false;
      this._ptitle = null;
      this._reinforce = void 0;
      this._source = 'variant';
      this.lastModule = mod || (list[0] && list[0].module) || null;
      this.lastSubmodule = null;
      this.items = list.map((q) => ({ ...q, _saved: false }));
      this.idx = 0;
      this.picked = '';
      this.multiSel = [];
      this.right = 0;
      this.streak = 0;
      this.bestStreak = 0;
      this.autoSaved = false;
      this.resultSent = false;
      this.percentile = null;
      this.session = true;
      this.startQTimer();
      this.saveSession();
      toastOk('已进入同模板变式题（' + this.items.length + ' 题）');
    },
    async practiceVariants() {
      if (!this.cur || !this.cur.id || this.cur._sz || this.variantLoading) return;
      this.variantLoading = true;
      try {
        const d = await fetchQuestionVariants(this.cur.id, 5, anonUid());
        const list = (d && Array.isArray(d.items) ? d.items : []).filter((q) => q && q.id !== this.cur.id);
        if (!list.length) {
          toastInfo('本题暂无现成变式题，可点 AI 解析延伸');
          return;
        }
        this.startVariantItems(list, this.cur.module || this.lastModule);
      } catch (e) {
        toastInfo('本题暂无现成变式题，可点 AI 解析延伸');
      } finally {
        this.variantLoading = false;
      }
    },
    toggleMat() {
      this.matOpen = { ...this.matOpen, [this.idx]: !this.matOpen[this.idx] };
    },
    modName(m) {
      return MODULES[m] ? moduleLabel(m) : m === 'shenlun' ? '申论' : m || '未知';
    },
    // 导航栏标题随会话来源（卷名 / 错题重练 / 每日一练 / 模块 · 专项练习），与小程序 navTitleFor 同口径；非会话态回「刷题」
    syncNavTitle() {
      const title = practiceNavTitle(
        {
          session: this.session,
          ptitle: this._ptitle,
          source: this._source,
          daily: this._daily,
          dailyPast: this._dailyPast,
          shizheng: this._shizheng,
          szPast: this._szPast,
          reinforce: !!this._reinforce,
          module: this.lastModule,
          submodule: this.lastSubmodule,
        },
        (m) => this.modName(m)
      );
      if (title === this._navTitle) return;
      if (!practicePageOnTop(getCurrentPages())) return;
      this._navTitle = title;
      uni.setNavigationBarTitle({ title, fail: () => {} });
    },
    imgUrl(p) {
      return /^https?:/.test(p) ? p : (BASE_URL || location.origin) + p;
    },
    schedulePreloadImages() {
      // #ifdef H5
      if (this._preloadTimer) clearTimeout(this._preloadTimer);
      if (!this.session || !this.items || !this.items.length) return;
      this._preloadTimer = setTimeout(() => {
        this._preloadTimer = null;
        if (!this.session || !this.items || !this.items.length) return;
        preloadQuestionImages(this.items, this.idx + 1, (p) => this.imgUrl(p), 5);
      }, 120);
      // #endif
    },
    previewImg(p) {
      uni.previewImage({ urls: [this.imgUrl(p)] });
    },
    syncDailyGoal() {
      if (this._goalSynced) return;
      this._goalSynced = true;
      request('/api/profile?uid=' + anonUid())
        .then((d) => {
          const g = adoptServerDailyGoal(this.dailyGoal, d && d.profile);
          if (g != null) {
            this.dailyGoal = g;
            uni.setStorageSync('dailyGoal', g);
          }
          const p = adoptServerPracticePrefs(
            { groupSize: this.groupSize, timedMode: this.timedMode, autoNext: this.autoNext, excludeSz: this.excludeSz },
            d && d.profile
          );
          if (p.groupSize != null) {
            this.groupSize = p.groupSize;
            uni.setStorageSync('groupSize', p.groupSize);
          }
          if (p.timedMode != null) {
            this.timedMode = p.timedMode;
            uni.setStorageSync('timedMode', p.timedMode ? '1' : '');
          }
          if (p.autoNext != null) {
            this.autoNext = p.autoNext;
            uni.setStorageSync('autoNextOff', p.autoNext ? '' : '1');
          }
          if (p.excludeSz != null) {
            this.excludeSz = p.excludeSz;
            uni.setStorageSync('excludeShuzituili', p.excludeSz ? '1' : '');
            uni.removeStorageSync('prefetchPack');
          }
        })
        .catch(() => {});
    },
    goMini() {
      uni.navigateTo({ url: '/pkgA/exam/exam?mini=1' });
    },
    goExamList() {
      uni.navigateTo({ url: '/pkgA/exam/list' });
    },
    openPoster() {
      uni.navigateTo({ url: '/pkgA/social/poster' });
    },
    // 顶栏星星与错题本收藏 tab 同口径：云收藏对账后刷新本机列表（别处收藏过的题星星也亮）
    async syncFavs() {
      const seq = this._favSeq || 0;
      const list = await syncCloudFavs();
      if (!list) return;
      if ((this._favSeq || 0) !== seq) {
        uni.setStorageSync('favQuestions', this.favs);
        return;
      }
      this.favs = list;
    },
    toggleFav() {
      if (!this.cur) return;
      const qid = this.cur._sz ? null : this.cur.id;
      const i = this.favs.findIndex((f) => f.question === this.cur.question);
      if (i >= 0) {
        this.favs.splice(i, 1);
        this._favSeq = (this._favSeq || 0) + 1;
        this.favPop = false;
        if (qid) removeFav(qid).catch(() => {});
        toastInfo('已取消收藏');
      } else {
        const favQ = this.cur.question;
        if (qid) setFav(qid).catch(() => this.favLocalOnly(favQ));
        const { question, options, answer, explanation, hs_explanation, xp_explanation, xp_school, module, submodule, is_real, exam_year, exam_region, image, images, option_imgs, image_credit } = this.cur;
        this.favs.unshift({ t: Date.now(), id: qid || null, question, options, answer, explanation, hs_explanation, xp_explanation, xp_school, module: this.cur._sz ? '时政' : module, submodule, is_real, exam_year, exam_region, image, images, option_imgs, image_credit });
        if (this.favs.length > 200) this.favs.length = 200;
        this.favPop = true;
        if (this._favPopT) clearTimeout(this._favPopT);
        this._favPopT = setTimeout(() => { this.favPop = false; }, 280);
        toastOk('已收藏，可在错题本查看');
      }
      uni.setStorageSync('favQuestions', this.favs);
    },
    favLocalOnly(question) {
      this.favs = markFavLocalOnly(uni.getStorageSync('favQuestions') || [], question);
      uni.setStorageSync('favQuestions', this.favs);
    },
    loginNudgeGo() {
      trackEvent('login_nudge_click');
      uni.navigateTo({ url: '/pkgA/user/login' });
    },
    dismissLoginNudge() {
      this.loginNudgeOff = true;
      uni.setStorageSync('loginNudgeDismissed', '1');
      trackEvent('login_nudge_dismiss');
    },
    // #ifdef H5
    async initPushNudge() {
      if (this.pushNudge || uni.getStorageSync('pushNudgeOff')) return;
      if (isNudgeCoolingDown(uni.getStorageSync('pushNudgeShownAt'))) return;
      if (!('serviceWorker' in navigator) || !('PushManager' in window)) return;
      if (typeof Notification !== 'undefined' && Notification.permission === 'denied') return;
      try {
        const { key } = await request('/api/push/pubkey');
        if (!key) return;
        this._pushKey = key;
        const reg = await navigator.serviceWorker.ready;
        if (await reg.pushManager.getSubscription()) return;
        this.pushNudge = true;
        uni.setStorageSync('pushNudgeShownAt', Date.now());
        trackEvent('push_nudge_show');
      } catch (e) {
        /* 推送不可用不打扰 */
      }
    },
    async pushNudgeGo() {
      try {
        if ((await requestNotificationPermission()) !== 'granted') {
          uni.showToast({ title: '需要通知权限才能推送', icon: 'none' });
          trackEvent('push_nudge_fail', null, 'denied');
          return;
        }
        const pad = '='.repeat((4 - (this._pushKey.length % 4)) % 4);
        const raw = atob((this._pushKey + pad).replace(/-/g, '+').replace(/_/g, '/'));
        const bytes = new Uint8Array(raw.length);
        for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
        const reg = await navigator.serviceWorker.ready;
        const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes });
        await request('/api/push/subscribe', { method: 'POST', data: { uid: anonUid(), sub: sub.toJSON() } });
        this.pushNudgeDone = true;
        trackEvent('push_nudge_ok');
      } catch (e) {
        uni.showToast({ title: '开启失败，请稍后再试', icon: 'none' });
        trackEvent('push_nudge_fail', null, 'error');
      }
    },
    dismissPushNudge() {
      this.pushNudge = false;
      uni.setStorageSync('pushNudgeOff', '1');
      trackEvent('push_nudge_dismiss');
    },
    // #endif
    reinforceWeak(w) {
      this.startReinforce({ module: w.module, submodule: w.submodule, tag3: w.tag3, count: 5, source: 'session-report' });
    },
    // 完成页归卷态：按卷会话（_ptitle 非空）显卷名与回卷库出路；模板方法调用规避非响应式 _ptitle
    paperFinish() {
      return paperFinishState(this._ptitle);
    },
    // 完成页错题重练入口（按卷/普通练习）：模板方法调用规避非响应式 _ptitle 影响的缓存
    wrongRetry() {
      return wrongRetryPlan(this.items, this._ptitle);
    },
    // 完成页固定底栏两出路（与小程序 doneBarPlan 同口径）；模板方法调用规避非响应式 _ptitle
    doneBar() {
      return doneBarPlan(this.items, this._ptitle, this.beiMode, this.backLabel);
    },
    doneAct(act) {
      if (act === 'redo') this.retryWrong();
      else if (act === 'retry') this.retryGroup();
      else if (act === 'list') this.goExamList();
      else this.quit();
    },
    // 完成页「只重练本组/本卷错题」：就地以本会话答错题重开会话，保留 _source/_ptitle/lastModule；落 pendingSession 供刷新/前进恢复
    retryWrong() {
      const plan = wrongRetryPlan(this.items, this._ptitle);
      const wrong = paperWrongItems(this.items);
      if (!plan || !wrong.length) return;
      this.items = wrong;
      this.idx = 0;
      this.picked = '';
      this.multiSel = [];
      this.right = 0;
      this.streak = 0;
      this.bestStreak = 0;
      this.autoSaved = false;
      this.resultSent = false;
      this.percentile = null;
      this.session = true;
      this.startQTimer();
      this.saveSession();
      uni.showToast({ title: plan.toast, icon: 'none' });
    },
    // 完成页「再来一组」：错题重练场次重用同一组错题，其余按原模块重新抽题
    retryGroup() {
      if (this._redoItems && this._redoItems.length && !this.lastModule) {
        this.items = this._redoItems.map((q) => ({ ...q, _saved: false }));
        this.idx = 0;
        this.picked = '';
        this.multiSel = [];
        this.right = 0;
        this.streak = 0;
        this.bestStreak = 0;
        this.autoSaved = false;
        this.resultSent = false;
        this.percentile = null;
        this.session = true;
        this.startQTimer();
        this.saveSession();
        uni.showToast({ title: '错题重练再来一组', icon: 'none' });
        return;
      }
      this.start(this.lastModule, this.lastSubmodule);
    },
    beginLoadState() {
      this.loadState = 'loading';
      this.loadSecs = 0;
      this.loadFailMsg = '';
      if (this._loadTick) clearInterval(this._loadTick);
      this._loadTick = setInterval(() => { this.loadSecs++; }, 1000);
    },
    endLoadState(failMsg) {
      if (this._loadTick) { clearInterval(this._loadTick); this._loadTick = null; }
      if (failMsg) {
        this.loadState = 'fail';
        this.loadFailMsg = failMsg;
      } else {
        this.loadState = '';
      }
    },
    async start(module, submodule, count, adaptive, forceReal, tag3, source, year) {
      this._redoItems = null;
      if (this._starting) return;
      this._starting = true;
      this._lastStartArgs = [module, submodule, count, adaptive, forceReal, tag3, source, year];
      this._reviewed = [];
      // 推荐埋点：记录本次练习的入口来源（reco/weak 等），随 answer_log 落库
      this._source = source || null;
      this._ptitle = null;
      this._reinforce = null;
      this.session = false;
      this.beginLoadState();
      this.lastModule = module;
      this.lastSubmodule = submodule || null;
      const limit = count || this.groupSize || 10;
      const realQ = forceReal
        ? '&real=1' + (year ? '&year=' + year : '')
        : this.realMode
        ? '&real=1' +
          (this.realYear ? '&year=' + this.realYear : '') +
          (this.realRegion ? '&region=' + encodeURIComponent(this.realRegion) : '')
        : '';
      const uid = uni.getStorageSync('anonUid');
      const uidQ = uid ? '&uid=' + encodeURIComponent(uid) : '';
      // 普通练习混入 ≤2 道本人到期错题（服务端在真题/考点/自适应筛选下忽略）：抽题排除答过的题，否则永远碰不到自己的错题
      const mixQ = uid ? '&mix_due=1' : '';
      const adQ = adaptive && uid ? '&adaptive=1' : '';
      const grpQ = module === 'ziliao' && !submodule && !tag3 && !this.realMode ? '&grouped=1' : '';
      const tagQ = tag3 ? '&tag3=' + encodeURIComponent(tag3) : '';
      const exclSubVal = this.excludeSz && !submodule && !tag3 && (!module || module === 'shuliang') ? '数字推理' : '';
      const exclSubQ = exclSubVal ? '&exclude_sub=' + encodeURIComponent(exclSubVal) : '';
      const exclMixQ = this.excludeSz && (!module || module === 'shuliang') ? '&exclude_sub=' + encodeURIComponent('数字推理') : '';
      const leadQid = this._leadQid || null;
      const leadPick = this._leadPick || null;
      this._leadQid = null;
      this._leadPick = null;
      try {
        // 领跑题（SEO 题目页深链）与题包并行取；取不到（下线/404/超时）静默按原题包开练
        const leadP = leadQid
          ? request('/api/question/' + leadQid, { timeout: 8000 }).then((r) => (r && r.item) || null).catch(() => null)
          : Promise.resolve(null);
        // 首页预取题包命中时零等待开练
        const pre = this.takePrefetch(module, limit, uid, submodule, adaptive, forceReal, tag3);
        let d = pre
          ? { items: pre }
          : await request(
              '/api/questions?limit=' + limit + realQ + uidQ + mixQ + adQ + grpQ + tagQ +
                (module ? '&module=' + module : '') +
                (submodule ? '&submodule=' + encodeURIComponent(submodule) : '') +
                exclSubQ,
              { timeout: 20000 }
            );
        if (!d.items.length && tag3) {
          d = await request(
            '/api/questions?limit=' + limit + realQ + uidQ + adQ +
              (module ? '&module=' + module : '') +
              (submodule ? '&submodule=' + encodeURIComponent(submodule) : '') +
              exclSubQ
          );
        }
        if (!d.items.length && submodule) {
          this.lastSubmodule = null;
          d = await request('/api/questions?limit=' + limit + realQ + uidQ + mixQ + (module ? '&module=' + module : '') + exclMixQ);
        }
        if (!d.items.length && this.realMode && (this.realYear || this.realRegion)) {
          uni.showToast({ title: '该年份/地区暂无此模块真题，已放宽筛选', icon: 'none' });
          d = await request('/api/questions?limit=' + limit + '&real=1' + uidQ + (module ? '&module=' + module : '') + exclMixQ);
        }
        if (!d.items.length && this.realMode) {
          uni.showToast({ title: '真题还在搜集中，已切回题库模式', icon: 'none' });
          d = await request('/api/questions?limit=' + limit + uidQ + mixQ + (module ? '&module=' + module : '') + exclMixQ);
        }
        const lead = await leadP;
        const items = mergeLead(lead, d.items);
        if (!items.length) {
          this._starting = false;
          this.endLoadState('该模块暂无题目，换个模块试试');
          return;
        }
        this.items = items.map((q) => ({ ...q, _saved: false }));
        this.leadHint = leadQid && items[0].id === leadQid ? leadHintText(tag3, items.length) : '';
        this._plainStart =
          !(submodule || adaptive || forceReal || tag3 || this.realMode) && module !== 'ziliao';
        this._prefetched = false;
        this.idx = 0;
        this.picked = '';
        this.multiSel = [];
        this.right = 0;
        this.streak = 0;
        this.bestStreak = 0;
        this.autoSaved = false;
        this.resultSent = false;
        this.percentile = null;
        this.session = true;
        this.startQTimer();
        this.saveSession();
        uni.setStorageSync('lastModule', module || '');
        this.offline = false;
        this._autoRetried = false;
        flushOfflineQueue();
        // 落地页上点的那个选项就是作答：第 1 题直接出判定，不自动跳题，留给用户看解析
        if (this.leadHint && leadPick && this.cur && this.cur.options && this.cur.options[leadPick] != null) {
          this.$nextTick(() => {
            if (this.idx !== 0 || this.picked) return;
            this.pick(leadPick);
            if (this.autoTimer) {
              clearTimeout(this.autoTimer);
              this.autoTimer = null;
            }
          });
        }
      } catch (e) {
        // 无网络：尝试使用已下载的离线题包（本地判分，作答记录进队列待同步）
        const offItems = module ? drawOffline(module, limit) : null;
        if (offItems && offItems.length) {
          this.items = offItems.map((q) => ({ ...q, _saved: false }));
          this.idx = 0;
          this.picked = '';
          this.multiSel = [];
          this.right = 0;
          this.streak = 0;
          this.bestStreak = 0;
          this.autoSaved = false;
          this.resultSent = false;
          this.percentile = null;
          this.offline = true;
          this.session = true;
          this.startQTimer();
          uni.setStorageSync('lastModule', module || '');
          uni.showToast({ title: '当前无网络，已切换离线题包模式', icon: 'none', duration: 1800 });
        } else if (!this._autoRetried) {
          this._autoRetried = true;
          setTimeout(() => { if (!this.session) this.retryStart(); }, 1500);
        } else {
          this.endLoadState((e.message || '网络错误') + '（可在我的→离线题包提前下载）');
        }
      } finally {
        if (this.loadState !== 'fail') this.endLoadState();
        this._starting = false;
      }
    },
    fmtSecs(s) {
      return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
    },
    startQTimer() {
      this.stopQTimer();
      this.qsecs = 0;
      this.qTimer = setInterval(() => {
        this.qsecs++;
        if (this.timedMode && !this.examMode && !this.beiMode && this.qsecs === this.targetSecs + 1) {
          uni.showToast({ title: '超时了，考场上建议果断猜选跳过', icon: 'none' });
        }
      }, 1000);
    },
    stopQTimer() {
      if (this.qTimer) {
        clearInterval(this.qTimer);
        this.qTimer = null;
      }
    },
    toggleSfx() {
      this.sfxOn = !this.sfxOn;
      uni.setStorageSync('sfxOff', this.sfxOn ? '' : '1');
      uni.showToast({ title: this.sfxOn ? '音效已开启' : '音效已关闭', icon: 'none', duration: 800 });
    },
    toggleVibrate() {
      this.vibrateOn = !this.vibrateOn;
      uni.setStorageSync('vibrateOff', this.vibrateOn ? '' : '1');
      uni.showToast({ title: this.vibrateOn ? '震动已开启' : '震动已关闭', icon: 'none', duration: 800 });
    },
    playSfx(correct) {
      if (!this.sfxOn) return;
      // #ifdef H5
      try {
        const Ctx = window.AudioContext || window.webkitAudioContext;
        if (!this._actx) this._actx = new Ctx();
        const ctx = this._actx;
        const t = ctx.currentTime;
        const mk = (freq, start, dur) => {
          const o = ctx.createOscillator();
          const g = ctx.createGain();
          o.type = 'sine';
          o.frequency.value = freq;
          g.gain.setValueAtTime(0.12, t + start);
          g.gain.exponentialRampToValueAtTime(0.001, t + start + dur);
          o.connect(g).connect(ctx.destination);
          o.start(t + start);
          o.stop(t + start + dur);
        };
        if (correct) {
          mk(660, 0, 0.12);
          mk(880, 0.1, 0.18);
        } else {
          mk(220, 0, 0.25);
        }
      } catch (e) { /* 音效失败不影响刷题 */ }
      // #endif
      // #ifndef H5
      // 小程序 / App 无 WebAudio 合成能力 → 用触感反馈代替提示音
      uni.vibrateShort({ type: correct ? 'light' : 'heavy', fail: () => {} });
      // #endif
    },
    cycleFont() {
      this.fontLv = (this.fontLv + 1) % 3;
      uni.setStorageSync('fontLv', this.fontLv);
      uni.showToast({ title: '字号：' + ['小', '标准', '大'][this.fontLv], icon: 'none', duration: 800 });
    },
    acardClass(q, i) {
      if (i === this.idx) return 'cur';
      if (!q._picked) return '';
      if (this.examMode || (this.deferMode && !this.resultSent)) return 'cur';
      return this.isAnswerRight(q._picked, q.answer) ? 'ok' : 'bad';
    },
    flushPendingMulti() {
      if (!(this.deferMode || this.examMode) || this.resultSent || !this.cur || !this.isMulti || this.picked || !this.multiSel.length) return;
      const raw = Object.keys(this.cur.options || {}).filter((x) => this.multiSel.includes(x)).join('');
      const k = normAnswerLetters(raw || this.multiSel.join(''));
      this.multiSel = [];
      if (!k) return;
      this.cur._excl = pickWithExcl(this.cur._excl, k);
      this.picked = k;
      this.cur._picked = k;
      this.cur._secs = this.qsecs;
      this.stopQTimer();
      if (this.deferMode && !this.examMode) {
        const ok = this.isAnswerRight(k, this.cur.answer);
        this.recordStat(this.cur.module, ok, this.cur.submodule);
        savePStats(this.pstats);
        if (ok) this.right++;
        this.saveSession();
      }
    },
    jumpTo(i) {
      this.cardOpen = false;
      if (i === this.idx) return;
      this.flushPendingMulti();
      if (this.autoTimer) {
        clearTimeout(this.autoTimer);
        this.autoTimer = null;
      }
      if (this._advTimer) {
        clearTimeout(this._advTimer);
        this._advTimer = null;
      }
      const d = i - this.idx;
      this.navDir = Math.abs(d) === 1 ? (d > 0 ? 'next' : 'prev') : 'fade';
      this.qAnimSeq++;
      this.idx = i;
      this.picked = this.items[i]._picked || '';
      if (!this.picked) this.startQTimer();
    },
    async setReason(rz) {
      const q = this.cur;
      const next = q._reason === rz ? '' : rz;
      q._reason = next;
      this.$forceUpdate();
      if (q._mid) {
        try {
          await request('/api/mistakes/' + q._mid, { method: 'PATCH', data: { uid: anonUid(), error_reason: next } });
        } catch (e) { /* 非关键路径 */ }
      }
    },
    // #ifdef H5
    kbdLbl: formatKeyLabel,
    onShortcutChange(map) {
      this.shortcutMap = map;
    },
    onPKeydown(e) {
      if (typeof window === 'undefined') return;
      if (e.metaKey || e.ctrlKey || e.altKey || e.defaultPrevented) return;
      const tag = (e.target && e.target.tagName) || '';
      if (/INPUT|TEXTAREA|SELECT/.test(tag) || (e.target && e.target.isContentEditable)) return;
      if (e.key === 'Escape' && this.sideAiSelPill) {
        this.sideAiSelPill = null;
        return;
      }
      if (!this.session || !this.cur) return;
      if (this.cardOpen || this.toolsOpen || this.reportOpen || this.quitOpen || this.resumeOpen || this.kbdOpen || this.sideAiOpen) return;
      const k = e.key;
      const act = matchShortcut(e, this.shortcutMap);
      if (!act) return;
      void k;
      if (act === 'scratch') {
        e.preventDefault();
        this.toggleScratch();
        return;
      }
      if (act === 'exclude' && !this.examMode && this.cur && this.cur.id && !this.cur._sz) {
        e.preventDefault();
        this.excludeCurrentQuestion();
        return;
      }
      if (/^opt[A-D]$/.test(act) && !this.picked && !this.beiMode) {
        const K = act.slice(3);
        if (this.cur.options && this.cur.options[K] != null) {
          e.preventDefault();
          this.pick(K);
        }
      } else if (act === 'confirm' && this.isMulti && !this.picked && !this.beiMode && this.multiSel.length) {
        e.preventDefault();
        this.confirmMulti();
      } else if (act === 'confirm' && (this.picked || this.beiMode) && !this.examMode && (!this.deferMode || this.resultSent)) {
        e.preventDefault();
        this.next();
      } else if (act === 'prev' && this.idx > 0) {
        e.preventDefault();
        this.jumpTo(this.idx - 1);
      } else if (act === 'next' && this.idx + 1 < this.items.length) {
        e.preventDefault();
        this.jumpTo(this.idx + 1);
      }
    },
    // #endif
    toggleScratch() {
      this.scratchOpen = !this.scratchOpen;
    },
    excludeCurrentQuestion() {
      if (this.examMode || !this.cur || !this.cur.id || this.cur._sz) return;
      const q = this.cur;
      const qid = q.id;
      const origIdx = this.idx;
      if (this.autoTimer) { clearTimeout(this.autoTimer); this.autoTimer = null; }
      if (this._advTimer) { clearTimeout(this._advTimer); this._advTimer = null; }
      const res = removeSessionItem(this.items, origIdx);
      this._keepSideAiOnce = true;
      this.items = res.items;
      if (res.finished) {
        this.idx = 0;
        this.picked = '';
        this.multiSel = [];
        this.stopQTimer();
        uni.removeStorageSync('pendingSession');
        this.clearServerProgress();
        if (this.answeredCount > 0) this.finish();
        else this.leave();
      } else {
        this.navDir = 'next';
        this.qAnimSeq++;
        this.idx = res.nextIdx;
        this.picked = (this.cur && this.cur._picked) || '';
        this.multiSel = [];
        this.startQTimer();
        this.saveSession();
      }
      excludeQuestion(qid, anonUid()).catch(() => {});
      showUndoToast('已标为已会，不再抽到本题', () => {
        unexcludeQuestion(qid, anonUid()).catch(() => {});
        if (!this.session) return;
        const back = restoreSessionItem(this.items, origIdx, q);
        this._keepSideAiOnce = true;
        this.items = back.items;
        this.navDir = 'prev';
        this.qAnimSeq++;
        this.idx = back.idx;
        this.picked = q._picked || '';
        this.multiSel = [];
        this.startQTimer();
        this.saveSession();
        toastOk('已恢复本题');
      });
    },
    onSwipeStart(e) {
      if (!this._swipe) this._swipe = createSwipeTracker();
      const blocked = this.scratchOpen || this.cardOpen || this.toolsOpen || this.reportOpen || this.quitOpen || this.resumeOpen || this.kbdOpen || this.sideAiOpen;
      this._swipe.start(e, blocked);
    },
    onSwipeEnd(e) {
      if (!this._swipe) return;
      const blocked = this.scratchOpen || this.cardOpen || this.toolsOpen || this.reportOpen || this.quitOpen || this.resumeOpen || this.kbdOpen || this.sideAiOpen;
      const dir = this._swipe.end(e, blocked);
      if (dir === 'prev' && this.idx > 0) {
        this.jumpTo(this.idx - 1);
      } else if (dir === 'next') {
        if (this.idx + 1 < this.items.length) {
          this.jumpTo(this.idx + 1);
        } else if ((this.picked || this.beiMode) && !this.examMode && (!this.deferMode || this.resultSent)) {
          this.next();
        }
      }
    },
    onScratchChange({ key, hasStrokes }) {
      if (!!this.draftMap[key] !== !!hasStrokes) {
        this.draftMap = { ...this.draftMap, [key]: !!hasStrokes };
      }
    },
    toggleExclOpt(k) {
      if (this.beiMode || this.picked) return;
      this.cur._excl = toggleExcl(this.cur._excl, k, '').excl;
      this.$forceUpdate();
      this.saveSession();
    },
    pick(k) {
      if (this.picked) return;
      if (this.isMulti) {
        this.multiSel = this.multiSel.includes(k) ? this.multiSel.filter((x) => x !== k) : [...this.multiSel, k];
        return;
      }
      this.commitPick(k);
    },
    commitPick(k) {
      if (this.picked) return;
      k = normAnswerLetters(k) || k;
      this.cur._excl = pickWithExcl(this.cur._excl, k);
      this.picked = k;
      this.cur._picked = k;
      this.cur._secs = this.qsecs;
      this.stopQTimer();
      if (this.examMode) {
        if (this._advTimer) clearTimeout(this._advTimer);
        this._advTimer = setTimeout(() => {
          this._advTimer = null;
          if (!this.session || !this.examMode) return;
          if (this.idx + 1 < this.items.length) {
            this.next();
            return;
          }
          const un = this.items.findIndex((q) => !q._picked);
          if (un === -1) toastInfo('已全部作答，请检查后点击下方「交卷」');
          else {
            toastInfo('还有未答题目，已为你跳转');
            this.jumpTo(un);
          }
        }, 350);
        return;
      }
      if (this.deferMode && !this.resultSent) {
        // 整组作答：判对错延后到提交——只记选择与用时、静默累计分数，不揭示答案
        const ok = this.isAnswerRight(k, this.cur.answer);
        this.recordStat(this.cur.module, ok, this.cur.submodule);
        savePStats(this.pstats);
        if (ok) this.right++;
        this.saveSession();
        if (this._advTimer) clearTimeout(this._advTimer);
        this._advTimer = setTimeout(() => {
          this._advTimer = null;
          if (!this.session || !this.deferMode) return;
          if (this.idx + 1 < this.items.length) {
            this.next();
            return;
          }
          const un = this.items.findIndex((q) => !q._picked);
          if (un === -1) toastInfo('已全部作答，请检查后点击「提交看解析」');
          else {
            toastInfo('还有未答题目，已为你跳转');
            this.jumpTo(un);
          }
        }, 350);
        return;
      }
      const correct = this.isAnswerRight(k, this.cur.answer);
      // #ifdef H5
      announce(pickAnnounceText(correct, this.cur.answer, this.streak + (correct ? 1 : 0)));
      // #endif
      if (!this.beiMode) this.logAttempts([this.cur]);
      this.recordStat(this.cur.module, correct, this.cur.submodule);
      savePStats(this.pstats);
      this.playSfx(correct);
      if (this.vibrateOn) {
        let nativeHandled = false;
        // #ifdef H5
        nativeHandled = hapticNative(correct ? 'success' : 'medium');
        // #endif
        if (!nativeHandled) {
          try { uni.vibrateShort({ type: correct ? 'light' : 'medium', fail: () => {} }); } catch (e) { /* 不支持则忽略 */ }
        }
      }
      if (correct) {
        this.right++;
        this.streak++;
        if (this.streak > this.bestStreak) this.bestStreak = this.streak;
        const s = this.pstats;
        if (this.streak > (s.bestStreak || 0)) {
          s.bestStreak = this.streak;
          savePStats(s);
        }
        if (this.autoNext) {
          this.autoTimer = setTimeout(() => {
            this.autoTimer = null;
            if (this.picked === k) this.next();
          }, 1200);
        }
      } else {
        this.streak = 0;
        this.saveWrong();
        this.$nextTick(() => this.revealAfter());
      }
      this.saveSession();
    },
    // 答错时把「正确答案 + 解析」卡开头顶到判分横幅之上，否则在小屏上被横幅盖住看不到
    revealAfter() {
      try {
        const q = uni.createSelectorQuery().in(this);
        q.select('.after').boundingClientRect();
        q.selectViewport().scrollOffset();
        q.exec((res) => {
          const rect = res && res[0];
          if (!rect) return;
          const winH = uni.getSystemInfoSync().windowHeight || 0;
          const visibleBottom = winH - 150;
          const want = rect.top + 220;
          if (want <= visibleBottom) return;
          const cur = (res[1] && res[1].scrollTop) || 0;
          uni.pageScrollTo({ scrollTop: Math.max(0, cur + want - visibleBottom), duration: 200 });
        });
      } catch (e) {
        /* 不支持则不滚 */
      }
    },
    startDefault() {
      if (this.session) return;
      this.start(uni.getStorageSync('lastModule') || null, null, null, false, undefined, null, 'direct');
    },
    async relinkWrongMids() {
      const lost = unlinkedWrongItems(this.items);
      if (!lost.length) return;
      const items = this.items;
      let d;
      try {
        d = await request('/api/mistakes?uid=' + anonUid());
      } catch (e) { return; }
      const pre = lost.filter((q) => q._reason).map((q) => [q, q._reason]);
      if (this.items !== items || !relinkMistakeIds(items, d && d.items)) return;
      // 回填前用户已在本地选了错因：补发一次 PATCH
      pre.forEach(([q, rz]) => {
        if (q._mid && q._reason === rz) request('/api/mistakes/' + q._mid, { method: 'PATCH', data: { uid: anonUid(), error_reason: rz } }).catch(() => {});
      });
      this.$forceUpdate();
      if (this.session && items.some((x) => !x._picked)) this.saveSession();
    },
    async rateHs(q, up) {
      const val = up ? 'up' : 'down';
      const canceled = this.hsRated[q.id] === val;
      if (canceled) {
        const nextMap = { ...this.hsRated };
        delete nextMap[q.id];
        this.hsRated = nextMap;
        toastInfo('已取消反馈');
        return;
      }
      this.hsRated = { ...this.hsRated, [q.id]: val };
      try {
        await request('/api/rate', { method: 'POST', data: { question_id: q.id, up } });
      } catch (e) { /* 静默失败 */ }
      toastInfo(up ? '感谢反馈' : '已记录，我们会核查这条解析');
    },
    toggleAutoNext() {
      this.autoNext = !this.autoNext;
      uni.setStorageSync('autoNextOff', this.autoNext ? '' : '1');
      request('/api/profile', { method: 'POST', data: { uid: anonUid(), auto_next: this.autoNext ? 1 : 0 } }).catch(() => {});
      uni.showToast({ title: this.autoNext ? '答对自动跳下一题' : '答对后停留看解析', icon: 'none', duration: 1200 });
    },
    toggleTimed() {
      this.timedMode = !this.timedMode;
      uni.setStorageSync('timedMode', this.timedMode ? '1' : '');
      request('/api/profile', { method: 'POST', data: { uid: anonUid(), timed_mode: this.timedMode ? 1 : 0 } }).catch(() => {});
      uni.showToast({ title: this.timedMode ? '限时训练开启：按考场建议用时倒计时' : '已关闭限时训练', icon: 'none', duration: 1500 });
    },
    toggleBei() {
      this.beiMode = !this.beiMode;
      uni.setStorageSync('beiMode', this.beiMode ? '1' : '');
      uni.showToast({ title: this.beiMode ? '背题模式：直接看答案解析，不计入正确率' : '已切回做题模式', icon: 'none', duration: 1500 });
    },
    hasKey(ans, k) {
      return normAnswerLetters(ans).indexOf(k) !== -1;
    },
    ansKeys(ans) {
      const n = normAnswerLetters(ans);
      return n ? n.split('') : [];
    },
    optClass(k) {
      if (this.examMode || (this.deferMode && !this.resultSent)) return this.hasKey(this.picked, k) || this.multiSel.includes(k) ? 'sel' : '';
      if (this.beiMode) return this.hasKey(this.cur.answer, k) ? 'right' : '';
      if (!this.picked) return this.multiSel.includes(k) ? 'sel' : '';
      if (this.hasKey(this.cur.answer, k)) return 'right';
      if (this.hasKey(this.picked, k)) return 'wrong';
      return 'dim';
    },
    confirmMulti() {
      if (this.picked || !this.multiSel.length) return;
      const raw = Object.keys(this.cur.options || {}).filter((x) => this.multiSel.includes(x)).join('');
      const k = normAnswerLetters(raw || this.multiSel.join(''));
      this.multiSel = [];
      this.commitPick(k);
    },
    async saveWrong() {
      const q = this.cur;
      if (q._saved) return;
      const optText = Object.entries(q.options).map(([k, v]) => `${k}.${v}`).join(' ');
      try {
        const res = await request('/api/mistakes', {
          method: 'POST',
          data: {
            uid: anonUid(),
            question_id: q._sz ? null : q.id || null,
            module: q.module,
            question_type: q.question_type || q.submodule,
            question_text: q.question + '\n' + optText,
            user_answer: this.picked,
            correct_answer: q.answer,
            explanation: q.hs_explanation || q.explanation || '',
          },
        });
        q._mid = res.id;
        if (q._reason) {
          request('/api/mistakes/' + q._mid, { method: 'PATCH', data: { uid: anonUid(), error_reason: q._reason } });
        }
        q._saved = true;
        this.autoSaved = true;
      } catch (e) {
        // 断网：错题进本地队列，联网后补传
        enqueueMistake({
          uid: anonUid(),
          question_id: q._sz ? null : q.id || null,
          module: q.module,
          question_type: q.question_type || q.submodule,
          question_text: q.question + '\n' + optText,
          user_answer: this.picked,
          correct_answer: q.answer,
          explanation: q.hs_explanation || q.explanation || '',
        });
        q._saved = true;
        this.autoSaved = true;
      }
      // 回包晚于作答时的 saveSession，补写快照让 _mid/_saved 跨退出/刷新不丢（否则恢复后错因自评无 mid 可 PATCH）
      if (this.session && this.items.some((x) => !x._picked)) {
        this.saveSession();
        return;
      }
      // 已「退出并保留」才回包：直接补进已存快照；「不保留」快照已清则不重建
      const kept = patchPendingMistake(uni.getStorageSync('pendingSession'), q);
      if (kept) uni.setStorageSync('pendingSession', kept);
    },
    goBook() {
      uni.switchTab({ url: '/pages/book/book' });
    },
    goShenlun() {
      uni.navigateTo({ url: '/pkgA/shenlun/shenlun' });
    },
    next() {
      this.flushPendingMulti();
      if (this.autoTimer) {
        clearTimeout(this.autoTimer);
        this.autoTimer = null;
      }
      if (this._advTimer) {
        clearTimeout(this._advTimer);
        this._advTimer = null;
      }
      this.navDir = 'next';
      this.qAnimSeq++;
      this.idx++;
      this.picked = (this.items[this.idx] && this.items[this.idx]._picked) || '';
      this.saveSession();
      if (this.session && this.idx >= this.items.length - 3) this.prefetchNextGroup();
      if (this.cur && !this.picked) this.startQTimer();
      else this.stopQTimer();
      if (!this.cur) {
        this.scratchOpen = false;
        this.clearScratchData();
        this.markDailyDone();
        this.markShizhengDone();
        this.submitResult();
      }
    },
    clearScratchData() {
      clearPersistedScratch('kgScratch:practice');
      if (this.$refs.scratchpad && this.$refs.scratchpad.resetAll) this.$refs.scratchpad.resetAll();
      this.draftMap = {};
    },
    // 已全部答完却没走到完成页就离开（顶栏/浏览器返回、页内退出）：视同完成——落成绩、每日一练/时政打卡，不再静默丢掉这一组
    finalizeIfAnswered() {
      if (this._shizheng && this.session && !this.resultSent && !this.examMode && !this.beiMode) {
        if (!allAnswered(this.items)) return false;
        this.markShizhengDone();
        this.submitResult(true);
        return true;
      }
      if (!this.session || this.resultSent || this.examMode || this.beiMode || this._shizheng) return false;
      if (!allAnswered(this.items)) return false;
      // 整组作答未点提交就离开：按已作答判分补错题入库（与 finishDefer 同口径），再静默落成绩
      if (this.deferMode) {
        this.items.forEach((q) => {
          if (q._picked && !this.isAnswerRight(q._picked, q.answer)) this.saveExamWrong(q);
        });
      }
      this.markDailyDone(true);
      this.submitResult(true);
      return true;
    },
    // silent：离页视同完成，只落数据（成绩/历史/作答补报），不出完成页才有的提示与到期数
    async submitResult(silent = false) {
      if (this.beiMode || this.resultSent || !this.items.length) return;
      this.dailyStats = null;
      this.dailyErr = false;
      this.resultSent = true;
      this.dailyBoard = [];
      this.pushNudge = false;
      this.pushNudgeDone = false;
      this.dueReview = 0;
      this.loginNudgeOff =
        !!getAuthUser() ||
        !!uni.getStorageSync('loginNudgeDismissed') ||
        isNudgeCoolingDown(uni.getStorageSync('loginNudgeShownAt'));
      if (this.loginNudgeN && !silent) trackEvent('login_nudge_show');
      if (this.loginNudgeN && !silent) uni.setStorageSync('loginNudgeShownAt', Date.now());
      const items = this.items;
      uni.removeStorageSync('pendingSession');
      this.clearServerProgress();
      try {
        const hist = uni.getStorageSync('practiceHistory') || [];
        hist.unshift({
          t: Date.now(),
          uid: anonUid(),
          module: this.lastModule || '',
          n: this.items.length,
          correct: this.right,
          secs: this.totalSecs,
          exam: this._wasExam ? (this.items.length > 50 ? 'full' : 'mini') : '',
        });
        uni.setStorageSync('practiceHistory', hist.slice(0, 100));
      } catch (e) { /* 非关键路径 */ }
      this._wasExam = false;
      try {
        const d = await request('/api/practice_result', {
          method: 'POST',
          data: { uid: anonUid(), module: this.lastModule || '', n: this.items.length, correct: this.right, secs: this.totalSecs }
        });
        if (d.percentile != null) this.percentile = d.percentile;
      } catch (e) { /* 非关键路径 */ }
      await this.logAttempts(items);
      if (silent) return;
      await this.syncRedoReviews();
      this.loadDueReview();
      // #ifdef H5
      if (items.length >= 5) this.initPushNudge();
      // #endif
    },
    // 复习推进由 /api/answer_log 服务端统一完成（任何场次答对曾错题都算）；这里只等在途落库请求回来，汇总效果报告
    async syncRedoReviews() {
      this.redoReport = null;
      this.fixReport = null;
      try { await Promise.all((this._logPending || []).map((p) => p.catch(() => null))); } catch (e) { /* 非关键路径 */ }
      this._logPending = [];
      const reviewed = this._reviewed || [];
      this._reviewed = [];
      const isRedo = this._redoItems && this._redoItems.length && !this.lastModule;
      if (isRedo) {
        const answered = this.items.filter((q) => q._picked && q.mistake_id);
        if (!answered.length) return;
        const fixed = answered.filter((q) => this.isAnswerRight(q._picked, q.answer)).length;
        this.redoReport = { fixed, still: answered.length - fixed, mastered: reviewedMasteredCount(reviewed) };
        return;
      }
      if (reviewed.length) this.fixReport = { n: reviewed.length, mastered: reviewedMasteredCount(reviewed) };
    },
    async loadDueReview() {
      try {
        const r = await request('/api/review?uid=' + encodeURIComponent(anonUid()));
        this.dueReview = r.total || (r.items || []).length;
      } catch (e) { /* 非关键路径 */ }
    },
    fixReportText,
    goReview() {
      trackEvent('review_entry_click', 'practice_done');
      uni.setStorageSync('autoStartReview', 1);
      uni.switchTab({ url: '/pages/book/book' });
    },
    async logAttempts(qs) {
      try {
        let uid = uni.getStorageSync('anonUid');
        if (!uid) {
          uid = 'u' + Date.now().toString(36) + Math.random().toString(36).slice(2, 10);
          uni.setStorageSync('anonUid', uid);
        }
        const pending = qs.filter((q) => q._picked && !q._logged);
        const items = pending.map((q) => ({
          qid: q._sz ? null : q.id || null,
          mid: q.mistake_id || q.due_mid || undefined,
          module: q.module || this.lastModule || null,
          submodule: q.submodule || null,
          correct: this.isAnswerRight(q._picked, q.answer),
          secs: q._secs || 0,
          picked: q._picked,
          source: this._source || null,
        }));
        if (items.length) {
          // 先标记再发请求，避免请求在途期间并发调用重复落库
          pending.forEach((q) => { q._logged = true; });
          const p = request('/api/answer_log', { method: 'POST', data: { uid, items } });
          (this._logPending = this._logPending || []).push(p);
          try {
            const r = await p;
            if (r && Array.isArray(r.reviewed) && r.reviewed.length) {
              this._reviewed = (this._reviewed || []).concat(r.reviewed);
              // 回包晚于作答时的 saveSession，补写快照让 reviewed 跨刷新不丢；已全答完则不重复清快照
              if (this.session && this.items.some((q) => !q._picked)) this.saveSession();
            }
          } catch (err) {
            // 断网：进本地队列，恢复网络后自动同步（按 key 去重）
            enqueueAnswers(uid, items.map((it, i) => ({ ...it, t: Date.now() + i })));
          }
        }
      } catch (e) { /* 非关键路径 */ }
    },
    quit() {
      const sum = quitSummary(this.items, this.session && !this.examMode && !this.deferMode && !this.beiMode);
      if (!sum) {
        this.leave(false);
        return;
      }
      this.quitSum = sum;
      this.quitOpen = true;
    },
    leave(keep) {
      const done = this.finalizeIfAnswered();
      if (!this.beiMode && this.items.length) this.logAttempts(this.items);
      this._reviewed = [];
      this._logPending = [];
      if (done) {
        // 视同完成：submitResult 已清本机/远端快照
        this.clearScratchData();
      } else if (keep) {
        clearTimeout(this._ppTimer);
        this.pushPracticeProgress();
      } else {
        uni.removeStorageSync('pendingSession');
        if (!this.beiMode && !this.examMode && !this._shizheng) this.clearServerProgress();
        this.clearScratchData();
      }
      this.examMode = false;
      if (this.examTimer) {
        clearInterval(this.examTimer);
        this.examTimer = null;
      }
      this.session = false;
      this.resetSideAi();
      this.items = [];
      this.idx = 0;
      this.picked = '';
      this.cardOpen = false;
      this.scratchOpen = false;
      this.leadHint = '';
      this.stopQTimer();
      this.pstats = loadPStats();
      // H5 的 navigateBack 只是 history.go(-1) 且永不 fail：深链直达（页面栈仅 1 页）时会回到站外/整页重载
      if (getCurrentPages().length > 1) uni.navigateBack({ fail: () => uni.switchTab({ url: '/pages/home/home' }) });
      else uni.switchTab({ url: '/pages/home/home' });
    },
  },
};
</script>

<style scoped>
.page { padding: var(--sp-16) var(--page-x) var(--sp-24); }
.page.has-bar { padding-bottom: calc(var(--bar-h) + var(--sp-24) + env(safe-area-inset-bottom, 0px)); }
.pskel { display: flex; flex-direction: column; align-items: center; gap: var(--sp-12); }
.pskel :deep(.kg-skel) { width: 100%; }
.pskel-hint { font-size: var(--fs-sub); color: var(--ink-2); }

/* 顶栏 */
.modechips { display: flex; flex-wrap: wrap; gap: var(--sp-8); margin-bottom: var(--sp-8); }
.topbar { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-12); min-height: var(--hit-min); margin-bottom: var(--sp-12); }
.top-mod { display: inline-flex; align-items: center; gap: var(--sp-8); min-height: var(--hit-min); min-width: 0; }
.pos { font-size: var(--fs-sub); color: var(--ink-2); }
.hstats { display: flex; align-items: center; gap: var(--sp-8); flex-shrink: 0; }
.timer { font-size: var(--fs-h3); font-weight: 600; color: var(--ink); }
.timer.examleft, .timer.overtime { color: var(--bad-strong); }
.cnt { font-size: var(--fs-sub); font-weight: 500; }
.cnt.okc { color: var(--ok-strong); }
.cnt.badc { color: var(--bad-strong); }
.cnt.fire { display: inline-flex; align-items: center; gap: var(--sp-4); color: var(--streak); }
.icon-btn { width: var(--hit-min); height: var(--hit-min); display: flex; align-items: center; justify-content: center; border-radius: var(--r-full); margin-right: calc(-1 * var(--sp-8)); transition: background-color var(--dur-fast) var(--ease-standard), transform var(--dur-fast) var(--ease-spring-snappy); }
.icon-btn:active { transform: scale(0.9); background: var(--fill); }
.tool-hover { background: var(--fill); }
.kg-tool.on { background: var(--warn-soft); }
.kg-tool.on-brand { background: var(--brand-soft); }
.kg-tool--ai { background: var(--brand-soft); }
.kg-tool.dis { opacity: 0.35; pointer-events: none; }
.qsp-trig { position: relative; }
.qsp-dot { position: absolute; top: 8px; right: 8px; width: 6px; height: 6px; border-radius: var(--r-full); background: var(--brand); }
.top-banner :deep(.kg-banner-clip),
.lead-tag :deep(.kg-banner-clip) { padding-bottom: var(--card-gap); }

/* 题面 */
.qhl { background: var(--warn-soft); color: var(--warn-strong); border-radius: var(--r-xs); padding: 0 2px; font-weight: 600; }
.qhl-tip { display: block; margin: var(--sp-8) 0 var(--sp-12); font-size: var(--fs-caption); color: var(--warn-strong); }

/* 作答后 */
.after { display: flex; flex-direction: column; gap: var(--sp-12); margin-top: var(--sp-12); animation: kg-fade-in var(--dur-base) var(--ease-decel); }
.reasons { display: flex; flex-wrap: wrap; align-items: center; gap: var(--sp-8); }
.rz-t { font-size: var(--fs-sub); color: var(--ink-2); margin-right: var(--sp-4); }
.rz {
  display: inline-flex; align-items: center; min-height: 40px; padding: 0 var(--sp-16); border-radius: var(--r-full);
  border: 1px solid var(--line); background: var(--card); font-size: var(--fs-sub); color: var(--ink-2);
  transition: background-color var(--dur-fast) var(--ease-standard), border-color var(--dur-fast) var(--ease-standard), color var(--dur-fast) var(--ease-standard), transform var(--dur-fast) var(--ease-spring-snappy);
}
.rz:active { transform: scale(0.95); }
.rz.on { border-color: var(--brand); background: var(--brand-soft); color: var(--brand-text); font-weight: 600; }
.tm-cmp { display: block; margin-bottom: var(--sp-8); font-size: var(--fs-sub); color: var(--ok-strong); }
.tm-cmp.over { color: var(--bad-strong); }
.hs-rate { display: flex; flex-wrap: wrap; align-items: center; gap: var(--sp-8); margin-bottom: var(--sp-8); }
.hs-rate.is-up :deep(.kg-btn:first-of-type) { background: var(--brand-soft); color: var(--brand-text); }
.hs-rate.is-down :deep(.kg-btn:last-of-type) { background: var(--bad-soft); }
.hs-rate-t, .hs-rate-done { font-size: var(--fs-sub); color: var(--ink-2); margin-right: var(--sp-4); }
.xp-k { display: block; font-size: var(--fs-sub); font-weight: 600; color: var(--warn-strong); margin-bottom: var(--sp-4); }
.xp-b { display: block; font-size: var(--fs-body); color: var(--ink-2); line-height: var(--lh-question); white-space: pre-wrap; }
.multi-bar { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); margin: var(--sp-12) 0 var(--sp-4); }
.multi-hint { font-size: var(--fs-caption); color: var(--ink-3); }
.deep-acts { display: flex; flex-direction: column; align-items: center; gap: var(--sp-8); }
.deep-acts :deep(.kg-btn--block) { width: 100%; }

/* 答题卡 */
.acard-grid { display: flex; flex-wrap: wrap; gap: var(--sp-8); padding: var(--sp-4) 0 var(--sp-12); }
.acard-n {
  width: var(--acard-cell); height: var(--acard-cell); line-height: var(--acard-cell); text-align: center; border-radius: var(--r-full);
  background: var(--fill); border: 1px solid var(--line); font-size: var(--fs-sub); color: var(--ink-2); box-sizing: border-box;
  transition: transform var(--dur-fast) var(--ease-spring-snappy), background-color var(--dur-fast) var(--ease-standard), border-color var(--dur-fast) var(--ease-standard);
}
.acard-n:active { transform: scale(0.92); }
.acard-n.ok { background: var(--ok-soft); border-color: var(--ok); color: var(--ok-strong); }
.acard-n.bad { background: var(--bad-soft); border-color: var(--bad); color: var(--bad-strong); }
.acard-n.skip { background: var(--fill); color: var(--ink-3); }
.acard-n.cur { outline: 2px solid var(--brand-soft-2); border-color: var(--brand); color: var(--brand-text); }
.acard-foot { display: block; font-size: var(--fs-sub); color: var(--ink-3); padding: var(--sp-4) 0 var(--sp-12); }

/* 工具 / 纠错 sheet */
.tool-row { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-12); min-height: var(--cell-h); border-bottom: 1px solid var(--line); }
.tool-row:last-child { border-bottom: 0; }
.tool-name { font-size: var(--fs-body); color: var(--ink); }
.tool-val { font-size: var(--fs-sub); color: var(--ink-3); flex-shrink: 0; }
.tool-val.on { color: var(--brand-text); font-weight: 600; }
.quit-tip { display: block; font-size: var(--fs-sub); color: var(--ink-3); line-height: 1.6; padding: var(--sp-4) 0 var(--sp-8); }
.sheet-acts { display: grid; gap: var(--sp-8); }
.rp-types { display: flex; flex-wrap: wrap; gap: var(--sp-8); margin-bottom: var(--sp-16); }
.rp-detail {
  width: 100%; box-sizing: border-box; min-height: 96px; background: var(--fill); border-radius: var(--r-sm);
  padding: var(--sp-12); font-size: var(--fs-body); color: var(--ink); margin-bottom: var(--sp-16);
}

/* 结算段 */
.sec { margin-top: var(--card-gap); }
.hero-s { display: block; margin-top: var(--sp-8); font-size: var(--fs-sub); color: var(--on-brand); opacity: 0.85; }
.sec-h { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); }
.sec-t { display: block; font-size: var(--fs-h3); font-weight: 600; color: var(--ink); margin-bottom: var(--sp-8); }
.sec-r { font-size: var(--fs-sub); font-weight: 600; color: var(--brand-text); }
.sec-tip { display: block; margin-top: var(--sp-8); font-size: var(--fs-caption); color: var(--ink-3); line-height: 1.6; }
.dsb-row { display: flex; align-items: center; gap: var(--sp-12); min-height: 40px; }
.dsb-name { flex: 1; min-width: 0; font-size: var(--fs-body); color: var(--ink); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.dsb-score { flex-shrink: 0; font-size: var(--fs-sub); color: var(--ink-2); }
.fr-t { font-size: var(--fs-sub); color: var(--ink-2); line-height: 1.6; }
.wr-row { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-12); min-height: var(--hit-min); }
.wr-l { display: flex; flex-direction: column; gap: var(--sp-4); min-width: 0; }
.wr-name { font-size: var(--fs-body); font-weight: 600; color: var(--ink); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.wr-meta { font-size: var(--fs-caption); color: var(--bad-strong); }
.mb-row { display: flex; align-items: center; gap: var(--sp-12); min-height: 32px; }
.mb-name { width: 64px; flex-shrink: 0; font-size: var(--fs-sub); color: var(--ink); }
.mb-bar { flex: 1; }
.mb-pct { width: 96px; flex-shrink: 0; text-align: right; font-size: var(--fs-caption); color: var(--ink-2); }
.nudge-t { display: block; font-size: var(--fs-body); font-weight: 600; color: var(--ink); }
.nudge-s { display: block; margin-top: var(--sp-4); font-size: var(--fs-caption); color: var(--ink-2); }
.done-acts { display: flex; flex-direction: column; gap: var(--sp-12); margin-top: var(--sp-24); }
/* 结算底栏：主按钮文案带题数（「只重练本组错题（N 题）」）时给主位更多宽度，375 不换行 */
.done-bar.done-bar--long :deep(.kg-btn--primary) { flex: 1.7; }
.done-bar :deep(.kg-btn) { min-width: 0; }

/* #ifdef H5 */
.page :deep(.kg-two__aside) { display: none; }
.side-card { margin-bottom: var(--card-gap); }
.side-h { display: flex; justify-content: space-between; align-items: center; gap: var(--sp-8); }
.side-t { display: block; font-size: var(--fs-h3); font-weight: 600; color: var(--ink); }
.side-hint { font-size: var(--fs-caption); color: var(--ink-3); }
.side-mat-body { margin-top: var(--sp-12); max-height: 46vh; overflow-y: auto; overscroll-behavior: contain; font-size: var(--fs-sub); color: var(--ink-2); line-height: var(--lh-question); white-space: pre-wrap; }
.side-grid { display: grid; grid-template-columns: repeat(6, var(--acard-cell)); justify-content: space-between; gap: var(--sp-8); max-height: 46vh; overflow-y: auto; padding-bottom: var(--sp-4); }
.kbd-row { display: flex; align-items: center; gap: var(--sp-4); margin-top: var(--sp-8); }
.side-kbd-trig { display: inline-flex; align-items: center; gap: var(--sp-4); min-height: 28px; cursor: pointer; }
.side-kbd-ico { transition: transform var(--dur-fast) var(--ease-standard); }
.side-kbd-ico.is-open { transform: rotate(180deg); }
.sai-sel-pill {
  position: fixed; z-index: var(--z-overlay); transform: translateX(-50%);
  display: inline-flex; align-items: center; gap: var(--sp-4);
  min-height: 36px; padding: 0 var(--sp-12); border-radius: var(--r-full);
  background: var(--brand); color: var(--on-brand); cursor: pointer;
  box-shadow: var(--sh-2); /* kg-allow */
  animation: kg-fade-in var(--dur-fast) var(--ease-decel);
}
.sai-sel-pill__t { font-size: var(--fs-caption); font-weight: 600; color: var(--on-brand); white-space: nowrap; }
@media (hover: hover) and (pointer: fine) {
  .page :deep(.kg-q__stem),
  .page :deep(.kg-q__mat-b),
  .page :deep(.side-mat-body),
  .page :deep(.kg-opt__b .q-text),
  .page :deep(.kg-ana__body),
  .page :deep(.xp-b) {
    user-select: text;
    -webkit-user-select: text;
  }
}
.kbd {
  display: inline-flex; align-items: center; justify-content: center; min-width: 24px; height: 24px; padding: 0 var(--sp-4); box-sizing: border-box;
  background: var(--fill); border: 1px solid var(--line); border-bottom-width: 2px; border-radius: var(--r-xs); font-size: var(--fs-caption); font-weight: 600; color: var(--ink-2);
}
.kbd-d { font-size: var(--fs-caption); color: var(--ink-2); margin-left: var(--sp-4); }
@media (min-width: 768px) {
  .page { max-width: 720px; margin: 0 auto; }
}
@media (min-width: 900px) {
  .page { max-width: 1064px; margin: 0 auto; }
  .page.has-bar { padding-bottom: var(--sp-24); }
  .page :deep(.kg-two__aside) { display: block; }
  .page :deep(.has-side-mat .kg-q__mat) { display: none; }
  .kg-tool, .acard-n, .rz, .tool-row, .icon-btn, .top-mod { cursor: pointer; }
}
@media (min-width: 1280px) {
  .page { max-width: 1120px; }
}
/* #endif */
</style>

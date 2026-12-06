import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import JobTimelineView from '@/views/JobTimelineView.vue'
import HarvestView from '@/views/HarvestView.vue'
import DagGraphView from '@/views/DagGraphView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    // 特殊视图：job-timeline
    { path: '/harvest', name: 'harvest', component: HarvestView, props: { moduleKey: 'harvest' } },
    { path: '/disease_ctrl', name: 'disease_ctrl', component: JobTimelineView, props: { moduleKey: 'disease_ctrl' } },
    // 特殊视图：dag-graph
    { path: '/trace_link', name: 'trace_link', component: DagGraphView, props: { moduleKey: 'trace_link' } },
    // 通用 CRUD 表格
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
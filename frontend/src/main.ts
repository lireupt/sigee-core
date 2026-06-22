import './assets/css/main.css'

import { createApp } from 'vue'
import type { RouteRecordRaw } from 'vue-router'
import { createRouter, createWebHistory } from 'vue-router'
import ui from '@nuxt/ui/vue-plugin'

import App from './App.vue'
import LocalIcon from './components/LocalIcon.vue'
import { resolveRouteGuardNavigation } from './router/guards'
import { useAuthStore } from './stores/auth'

const app = createApp(App)

const AuthLayout = () => import('./layouts/auth.vue')
const DefaultLayout = () => import('./layouts/default.vue')
const AdminLayout = () => import('./layouts/admin.vue')
const CompanyLayout = () => import('./layouts/company.vue')
const TutorLayout = () => import('./layouts/tutor.vue')
const DirectorLayout = () => import('./layouts/director.vue')
const SuperDirectorLayout = () => import('./layouts/super-director.vue')

const HomePage = () => import('./pages/index.vue')
const LoginPage = () => import('./pages/login.vue')
const CompanyLoginPage = () => import('./pages/company/login.vue')
const CompanyForgotPasswordPage = () => import('./pages/company/forgot-password.vue')
const CompanyResetPasswordPage = () => import('./pages/company/reset-password.vue')
const CompanyAccessActivationPage = () => import('./pages/company/activate/[token].vue')
const InviteLandingPage = () => import('./pages/invite.vue')
const CompanyRegisterPage = () => import('./pages/company/register.vue')
const CompanyInviteSignupPage = () => import('./pages/company/invite-signup.vue')
const CompanyPendingPage = () => import('./pages/company/pending.vue')
const DashboardPage = () => import('./pages/dashboard.vue')
const NotificationsPage = () => import('./pages/notifications.vue')
const StudentDashboardPage = () => import('./pages/student/dashboard.vue')
const StudentProfilePage = () => import('./pages/student/profile.vue')
const StudentAssignmentsPage = () => import('./pages/student/assignments.vue')
const StudentDailyLogPage = () => import('./pages/student/daily-log.vue')
const StudentDailySummaryReportPage = () => import('./pages/student/daily-summary-report.vue')
const StudentDailySummaryReportHistoryPage = () => import('./pages/student/daily-summary-report-history.vue')
const StudentNotificationsPage = () => import('./pages/student/notifications.vue')
const AdministratorDashboardPage = () => import('./pages/administrator/dashboard.vue')
const AdministratorProfilePage = () => import('./pages/administrator/profile.vue')
const AdministratorAdminsPage = () => import('./pages/administrator/admins.vue')
const AdministratorSuperDirectorsPage = () => import('./pages/administrator/super-directors.vue')
const AdministratorSchoolYearsPage = () => import('./pages/administrator/school-years.vue')
const AdministratorInstitutionProfilePage = () => import('./pages/administrator/institution-profile.vue')
const AdministratorAuditPage = () => import('./pages/administrator/audit.vue')
const CompanyDashboardPage = () => import('./pages/company/dashboard.vue')
const CompanyOnboardingPage = () => import('./pages/company/onboarding.vue')
const CompanyProfilePage = () => import('./pages/company/profile.vue')
const CompanyInternshipsPage = () => import('./pages/company/internships.vue')
const CompanyInternshipFormPage = () => import('./pages/company/internship-form.vue')
const CompanyInternshipDetailPage = () => import('./pages/company/internship-detail.vue')
const CompanyAssignmentsPage = () => import('./pages/company/assignments.vue')
const CompanyAssignmentDetailPage = () => import('./pages/company/assignment-detail.vue')
const CompanyAssignmentDailyLogPage = () => import('./pages/company/assignment-daily-log.vue')
const CompanyTutorModePage = () => import('./pages/company/tutor-mode.vue')
const CompanyTutorsPage = () => import('./pages/company/tutors.vue')
const CompanyLocationsPage = () => import('./pages/company/locations.vue')
const CompanyTutorInvitesPage = () => import('./pages/company/tutor-invites.vue')
const CompanyNotificationsPage = () => import('./pages/company/notifications.vue')
const TutorDashboardPage = () => import('./pages/tutor/dashboard.vue')
const TutorAssignmentsPage = () => import('./pages/tutor/assignments.vue')
const TutorAssignmentDetailPage = () => import('./pages/tutor/assignment-detail.vue')
const TutorAssignmentHistoryPage = () => import('./pages/tutor/assignment-history.vue')
const TutorAssignmentEvaluationPage = () => import('./pages/tutor/assignment-evaluation.vue')
const TutorInternshipsPage = () => import('./pages/tutor/internships.vue')
const TutorInternshipFormPage = () => import('./pages/tutor/internship-form.vue')
const TutorInternshipDetailPage = () => import('./pages/tutor/internship-detail.vue')
const TutorReviewPage = () => import('./pages/tutor/review.vue')
const TutorInviteAcceptPage = () => import('./pages/tutor/invite-accept.vue')
const TutorNotificationsPage = () => import('./pages/tutor/notifications.vue')
const TutorProfilePage = () => import('./pages/tutor/profile.vue')
const DirectorDashboardPage = () => import('./pages/director/dashboard.vue')
const DirectorProfilePage = () => import('./pages/director/profile.vue')
const DirectorStudentsPage = () => import('./pages/director/students.vue')
const DirectorYearTransitionPage = () => import('./pages/director/year-transition.vue')
const DirectorStudentImportPage = () => import('./pages/director/student-import.vue')
const DirectorStudentDetailPage = () => import('./pages/director/student-detail.vue')
const DirectorCompaniesPage = () => import('./pages/director/companies.vue')
const DirectorCompanyCatalogPage = () => import('./pages/director/company-catalog.vue')
const DirectorCompanyInvitesPage = () => import('./pages/director/company-invites.vue')
const DirectorCompanyTutorInvitesPage = () => import('./pages/director/company-tutor-invites.vue')
const DirectorCompanyDetailPage = () => import('./pages/director/company-detail.vue')
const DirectorOffersPage = () => import('./pages/director/offers.vue')
const DirectorOfferReviewPage = () => import('./pages/director/offer-review.vue')
const DirectorApplicationsPage = () => import('./pages/director/applications.vue')
const DirectorAssignmentsPage = () => import('./pages/director/assignments.vue')
const DirectorAssignmentDetailPage = () => import('./pages/director/assignment-detail.vue')
const DirectorDailyLogsPage = () => import('./pages/director/daily-logs.vue')
const DirectorDailyLogAssignmentPage = () => import('./pages/director/daily-logs/assignments/[id].vue')
const DirectorDailySummaryReportsPage = () => import('./pages/director/daily-summary-reports.vue')
const DirectorInvitesPage = () => import('./pages/director/invites.vue')
const DirectorNotificationsPage = () => import('./pages/director/notifications.vue')
const SuperDirectorDashboardPage = () => import('./pages/super-director/dashboard.vue')
const SuperDirectorProfilePage = () => import('./pages/super-director/profile.vue')
const SuperDirectorStudentsPage = () => import('./pages/super-director/students.vue')
const SuperDirectorStudentImportPage = () => import('./pages/super-director/student-import.vue')
const SuperDirectorStudentDetailPage = () => import('./pages/super-director/student-detail.vue')
const SuperDirectorStudentHistoryPage = () => import('./pages/super-director/student-history.vue')
const SuperDirectorStudentHistoryDetailPage = () => import('./pages/super-director/student-history-detail.vue')
const SuperDirectorCompaniesPage = () => import('./pages/super-director/companies.vue')
const SuperDirectorCompanyInvitesPage = () => import('./pages/super-director/company-invites.vue')
const SuperDirectorCompanyAssociationRequestsPage = () =>
  import('./pages/super-director/company-association-requests.vue')
const SuperDirectorCompanyDetailPage = () => import('./pages/super-director/company-detail.vue')
const SuperDirectorApplicationsPage = () => import('./pages/super-director/applications.vue')
const SuperDirectorAssignmentsPage = () => import('./pages/super-director/assignments.vue')
const SuperDirectorAssignmentDetailPage = () => import('./pages/super-director/assignment-detail.vue')
const SuperDirectorDailyLogAssignmentPage = () => import('./pages/super-director/daily-logs/assignments/[id].vue')
const SuperDirectorTimesheetsPage = () => import('./pages/super-director/timesheets.vue')
const SuperDirectorDirectorAssignmentsPage = () => import('./pages/super-director/director-assignments.vue')
const SuperDirectorGroupsPage = () => import('./pages/super-director/groups.vue')
const SuperDirectorGroupClassDirectorsPage = () => import('./pages/super-director/group-class-directors.vue')
const SuperDirectorCoursesPage = () => import('./pages/super-director/courses.vue')
const SuperDirectorClassGroupsPage = () => import('./pages/super-director/class-groups.vue')
const SuperDirectorAnnualClassGroupsPage = () => import('./pages/super-director/annual-class-groups.vue')
const SuperDirectorDocumentTemplatesPage = () => import('./pages/super-director/document-templates.vue')
const SuperDirectorDirectorInvitesPage = () => import('./pages/super-director/director-invites.vue')
const SuperDirectorStudentInvitesPage = () => import('./pages/super-director/student-invites.vue')
const SuperDirectorNotificationsPage = () => import('./pages/super-director/notifications.vue')
const NotFoundPage = () => import('./pages/not-found.vue')

const routes: RouteRecordRaw[] = [
  {
    path: '/',
    component: AuthLayout,
    meta: {
      public: true,
      guestOnly: true
    },
    children: [
      {
        path: '',
        component: HomePage
      },
      {
        path: 'login',
        component: LoginPage
      },
      {
        path: 'company/login',
        component: CompanyLoginPage
      },
      {
        path: 'company/forgot-password',
        component: CompanyForgotPasswordPage
      }
    ]
  },
  {
    path: '/',
    component: AuthLayout,
    meta: {
      public: true
    },
    children: [
      {
        path: 'company/reset-password',
        component: CompanyResetPasswordPage
      },
      {
        path: 'company/activate/:token',
        component: CompanyAccessActivationPage,
        meta: {
          inviteContext: true
        }
      },
      {
        path: 'invite/:token',
        component: InviteLandingPage,
        meta: {
          inviteContext: true
        }
      },
      {
        path: 'company/register',
        component: CompanyRegisterPage
      },
      {
        path: 'company/invite/:token',
        component: CompanyInviteSignupPage,
        meta: {
          inviteContext: true
        }
      },
      {
        path: 'tutor/invite/:token',
        component: TutorInviteAcceptPage,
        meta: {
          inviteContext: true,
          guestOnly: true,
          public: true
        }
      },
      {
        path: 'company/pending',
        component: CompanyPendingPage
      }
    ]
  },
  {
    path: '/',
    component: DefaultLayout,
    meta: {
      requiresAuth: true
    },
    children: [
      {
        path: 'dashboard',
        component: DashboardPage
      },
      {
        path: 'notifications',
        component: NotificationsPage
      },
      {
        path: 'student/dashboard',
        component: StudentDashboardPage
      },
      {
        path: 'student/profile',
        component: StudentProfilePage
      },
      {
        path: 'student/assignments',
        component: StudentAssignmentsPage
      },
      {
        path: 'student/daily-log',
        component: StudentDailyLogPage
      },
      {
        path: 'student/daily-summary-report',
        component: StudentDailySummaryReportPage
      },
      {
        path: 'student/daily-summary-report/history',
        component: StudentDailySummaryReportHistoryPage
      },
      {
        path: 'student/notifications',
        component: StudentNotificationsPage
      }
    ]
  },
  {
    path: '/settings/:pathMatch(.*)*',
    redirect: '/dashboard'
  },
  {
    path: '/administrator',
    component: AdminLayout,
    meta: {
      requiresAuth: true,
      platformAdminOnly: true
    },
    children: [
      {
        path: '',
        redirect: '/administrator/dashboard'
      },
      {
        path: 'dashboard',
        component: AdministratorDashboardPage
      },
      {
        path: 'profile',
        component: AdministratorProfilePage
      },
      {
        path: 'admins',
        component: AdministratorAdminsPage
      },
      {
        path: 'super-directors',
        component: AdministratorSuperDirectorsPage
      },
      {
        path: 'school-years',
        component: AdministratorSchoolYearsPage
      },
      {
        path: 'institution-profile',
        component: AdministratorInstitutionProfilePage
      },
      {
        path: 'audit',
        component: AdministratorAuditPage
      }
    ]
  },
  {
    path: '/company',
    component: CompanyLayout,
    meta: {
      requiresAuth: true,
      companyOnly: true
    },
    children: [
      {
        path: 'dashboard',
        component: CompanyDashboardPage
      },
      {
        path: 'internships',
        component: CompanyInternshipsPage
      },
      {
        path: 'internships/new',
        component: CompanyInternshipFormPage
      },
      {
        path: 'internships/:id',
        component: CompanyInternshipDetailPage
      },
      {
        path: 'internships/:id/edit',
        component: CompanyInternshipFormPage
      },
      {
        path: 'assignments',
        component: CompanyAssignmentsPage
      },
      {
        path: 'assignments/:id',
        component: CompanyAssignmentDetailPage
      },
      {
        path: 'assignments/:id/daily-log',
        component: CompanyAssignmentDailyLogPage
      },
      {
        path: 'tutor-mode',
        component: CompanyTutorModePage
      },
      {
        path: 'tutors',
        component: CompanyTutorsPage
      },
      {
        path: 'locations',
        component: CompanyLocationsPage
      },
      {
        path: 'tutor-invites',
        component: CompanyTutorInvitesPage
      },
      {
        path: 'notifications',
        component: CompanyNotificationsPage
      },
      {
        path: 'profile',
        component: CompanyProfilePage
      },
      {
        path: 'onboarding',
        component: CompanyOnboardingPage
      }
    ]
  },
  {
    path: '/tutor',
    component: TutorLayout,
    meta: {
      requiresAuth: true,
      tutorOnly: true
    },
    children: [
      { path: 'dashboard', component: TutorDashboardPage },
      { path: 'assignments', component: TutorAssignmentsPage },
      { path: 'assignments/:id', component: TutorAssignmentDetailPage },
      { path: 'assignments/:id/history', component: TutorAssignmentHistoryPage },
      { path: 'assignments/:id/evaluation', component: TutorAssignmentEvaluationPage },
      { path: 'internships', component: TutorInternshipsPage },
      { path: 'internships/new', component: TutorInternshipFormPage },
      { path: 'internships/:id', component: TutorInternshipDetailPage },
      { path: 'internships/:id/edit', component: TutorInternshipFormPage },
      { path: 'review', component: TutorReviewPage },
      { path: 'notifications', component: TutorNotificationsPage },
      { path: 'profile', component: TutorProfilePage }
    ]
  },
  {
    path: '/director',
    component: DirectorLayout,
    meta: {
      requiresAuth: true,
      directorOnly: true
    },
    children: [
      {
        path: '',
        redirect: '/director/dashboard'
      },
      {
        path: 'dashboard',
        component: DirectorDashboardPage
      },
      {
        path: 'profile',
        component: DirectorProfilePage
      },
      {
        path: 'overview',
        redirect: { path: '/director/assignments', query: { tab: 'closure' } }
      },
      {
        path: 'year-transition',
        redirect: '/director/students/year-transition'
      },
      {
        path: 'students',
        component: DirectorStudentsPage
      },
      {
        path: 'students/year-transition',
        component: DirectorYearTransitionPage
      },
      {
        path: 'students/import',
        component: DirectorStudentImportPage
      },
      {
        path: 'student-detail/:studentId',
        redirect: to => `/director/students/${to.params.studentId}`
      },
      {
        path: 'students/:studentId/:section?',
        component: DirectorStudentDetailPage
      },
      {
        path: 'companies',
        component: DirectorCompaniesPage
      },
      {
        path: 'company-catalog',
        component: DirectorCompanyCatalogPage
      },
      {
        path: 'company-invites',
        component: DirectorCompanyInvitesPage
      },
      {
        path: 'company-tutor-invites',
        component: DirectorCompanyTutorInvitesPage
      },
      {
        path: 'companies/:id',
        component: DirectorCompanyDetailPage
      },
      {
        path: 'courses',
        redirect: '/director/dashboard'
      },
      {
        path: 'offers',
        component: DirectorOffersPage
      },
      {
        path: 'offers/:id/review',
        component: DirectorOfferReviewPage
      },
      {
        path: 'applications',
        component: DirectorApplicationsPage
      },
      {
        path: 'assignments',
        component: DirectorAssignmentsPage
      },
      {
        path: 'assignments/:id/:section?',
        component: DirectorAssignmentDetailPage
      },
      {
        path: 'unassigned-students',
        redirect: { path: '/director/assignments', query: { tab: 'unassigned' } }
      },
      {
        path: 'assignments-attention',
        // Preserve the legacy ``?mode=`` query (low / near_complete) so old
        // deep links keep landing on the right attention queue.
        redirect: to => ({ path: '/director/assignments', query: { ...to.query, tab: 'attention' } })
      },
      {
        path: 'timesheets',
        // Legacy hours overview. The current Director workflow is based on
        // Diário de Estágio; keep old links compatible without keeping a second
        // operational table in the UI.
        redirect: to => ({
          path: '/director/daily-logs',
          query: typeof to.query.search === 'string'
            ? { search: to.query.search }
            : {}
        })
      },
      {
        path: 'daily-logs',
        component: DirectorDailyLogsPage
      },
      {
        path: 'daily-logs/assignments/:id',
        component: DirectorDailyLogAssignmentPage
      },
      {
        path: 'daily-summary-reports',
        component: DirectorDailySummaryReportsPage
      },
      {
        path: 'notifications',
        component: DirectorNotificationsPage
      },
      {
        path: 'invites',
        component: DirectorInvitesPage
      }
    ]
  },
  {
    path: '/super-director',
    component: SuperDirectorLayout,
    meta: {
      requiresAuth: true,
      superDirectorOnly: true
    },
    children: [
      {
        path: '',
        redirect: '/super-director/dashboard'
      },
      {
        path: 'dashboard',
        component: SuperDirectorDashboardPage
      },
      {
        path: 'profile',
        component: SuperDirectorProfilePage
      },
      {
        path: 'students',
        component: SuperDirectorStudentsPage
      },
      {
        path: 'students/import',
        component: SuperDirectorStudentImportPage
      },
      {
        path: 'students/invites',
        component: SuperDirectorStudentInvitesPage
      },
      {
        path: 'student-detail/:studentId',
        redirect: to => `/super-director/students/${to.params.studentId}`
      },
      {
        path: 'students/:studentId/:section?',
        component: SuperDirectorStudentDetailPage
      },
      {
        path: 'student-history',
        component: SuperDirectorStudentHistoryPage
      },
      {
        path: 'student-history/:studentProfileId',
        component: SuperDirectorStudentHistoryDetailPage
      },
      {
        path: 'companies',
        component: SuperDirectorCompaniesPage
      },
      {
        path: 'company-invites',
        component: SuperDirectorCompanyInvitesPage
      },
      {
        path: 'company-association-requests',
        component: SuperDirectorCompanyAssociationRequestsPage
      },
      {
        path: 'companies/:id',
        component: SuperDirectorCompanyDetailPage
      },
      {
        path: 'proposals/:id',
        component: DirectorOfferReviewPage,
        meta: { readonly: true }
      },
      {
        path: 'applications',
        component: SuperDirectorApplicationsPage
      },
      {
        path: 'assignments',
        component: SuperDirectorAssignmentsPage
      },
      {
        path: 'assignments/timesheets',
        component: SuperDirectorTimesheetsPage
      },
      {
        path: 'assignments/:id',
        component: SuperDirectorAssignmentDetailPage
      },
      {
        path: 'daily-logs/assignments/:id',
        component: SuperDirectorDailyLogAssignmentPage
      },
      {
        path: 'timesheets',
        redirect: '/super-director/assignments/timesheets'
      },
      {
        path: 'directors',
        redirect: '/super-director/director-assignments'
      },
      {
        path: 'director-assignments',
        component: SuperDirectorDirectorAssignmentsPage
      },
      {
        path: 'groups',
        component: SuperDirectorGroupsPage
      },
      {
        path: 'groups/:groupId/class-directors',
        component: SuperDirectorGroupClassDirectorsPage
      },
      {
        path: 'courses',
        component: SuperDirectorCoursesPage
      },
      {
        path: 'class-groups',
        component: SuperDirectorClassGroupsPage
      },
      {
        path: 'annual-class-groups',
        component: SuperDirectorAnnualClassGroupsPage
      },
      {
        path: 'annual-class-groups/:schoolYearId',
        component: SuperDirectorAnnualClassGroupsPage
      },
      {
        path: 'document-templates',
        component: SuperDirectorDocumentTemplatesPage
      },
      {
        path: 'invites',
        component: SuperDirectorDirectorInvitesPage
      },
      {
        path: 'invites/students',
        redirect: '/super-director/students/invites'
      },
      {
        path: 'notifications',
        component: SuperDirectorNotificationsPage
      }
    ]
  },
  {
    path: '/:pathMatch(.*)*',
    component: NotFoundPage,
    meta: {
      public: true
    }
  }
]

const router = createRouter({
  routes,
  history: createWebHistory()
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  return resolveRouteGuardNavigation(to, auth)
})

app.use(router)
app.use(ui)
app.component('UIcon', LocalIcon)
// eslint-disable-next-line vue/multi-word-component-names
app.component('Icon', LocalIcon)

app.mount('#app')

from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib import messages
from django.http import HttpResponse, JsonResponse
from django.views.generic import ListView, DetailView, CreateView, UpdateView, DeleteView, View
from django.urls import reverse_lazy
from django.db.models import Q
from django.utils import timezone
from datetime import datetime, timedelta
import json
from io import BytesIO
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from django.views.decorators.csrf import csrf_exempt
from django.core.mail import send_mass_mail
from django.template.loader import render_to_string
from django.core.mail import send_mail
import openpyxl
from openpyxl.utils import get_column_letter
from openpyxl.styles import Alignment
from openpyxl.styles import PatternFill
from django.views.decorators.csrf import csrf_protect
from django.conf import settings
import os
import shutil
import logging
import time

from .models import (
    Adherent,
    Section,
    Competence,
    GroupeCompetence,
    Seance,
    Evaluation,
    LienEvaluation,
    Palanquee,
    Lieu,
    LienInscriptionSeance,
    InscriptionSeance,
    ListeAttenteSeance,
    Exercice,
    MAX_INSCRITS_SEANCE_LIEN,
    MESSAGE_LISTE_ATTENTE_PROPOSEE,
)
from django.db import transaction
from .forms import AdherentForm, SectionForm, CompetenceForm, GroupeCompetenceForm, SeanceForm, EvaluationBulkForm, PalanqueeForm, NonAdherentInscriptionForm, AdherentPublicForm, ExerciceForm, ExerciceEvaluationForm, AdminInscriptionSeanceForm, AffectationSectionMasseForm, CommunicationSeanceForm, CommunicationAdherentsForm, GenererLienInscriptionForm
from .utils import (
    envoyer_lien_evaluation,
    envoyer_lien_evaluation_avec_cc,
    can_access_dashboard,
    est_voyage_seul,
    is_voyage,
    peut_consulter_adherents,
    get_adherent_profile,
    is_eleve_restreint,
    is_ma_fiche,
    peut_acceder_fiche_adherent,
    peut_modifier_fiche_adherent,
    formulaire_fiche_restreint,
    redirect_eleve_home,
)
from .models import PalanqueeEleve
from gestion.models import EvaluationExercice, GroupeCompetence, Competence, Exercice, Adherent
from django.contrib.admin.views.decorators import staff_member_required
from django.core.mail import EmailMessage
import tempfile
from gestion.palanquee_views import generer_fiche_palanquee_pdf, write_palanquee_pdf
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from gestion.utils import get_signature_html
from django.core.mail import EmailMultiAlternatives
from email.mime.image import MIMEImage
from django.contrib.auth.models import User, Group
from gestion.tokens import account_activation_token
from django.utils.http import urlsafe_base64_encode
from django.utils.encoding import force_bytes
from django.core.mail import send_mail
from django.conf import settings
from django.urls import reverse
from django.contrib.auth import get_user_model
from django.contrib.sites.shortcuts import get_current_site
from .utils import eleve_only, encadrant_only, admin_only, group_required, listes_diffusion_visibles, modeles_mail_adherents_visibles
from django.utils.decorators import method_decorator
from .models import ModeleMailSeance
from .models import Adherent, Section, ModeleMailAdherents, HistoriqueMailAdherents, CorpsMailPdfPalanquees
from django.template import engines
from django.utils.html import strip_tags
import html as html_lib

# Corps HTML par défaut si aucun contenu n'a encore été mémorisé (équivalent à email_pdf_palanquee.txt)
DEFAULT_CORPS_MAIL_PDF_PALANQUEES = """<p>Salut {{ palanquee.encadrant.prenom }},</p>
<p>Tu trouveras ci-joint la fiche de sécurité, le programme ainsi que la fiche de suivi de tes élèves pour la fosse du {{ seance.date|date:'d/m/Y' }}.</p>
<p>Comme à chaque fosse, j’en profite également pour rappeler certains points :</p>
<ol>
  <li>
    Il est impératif que nous soyons tous sorti de l’eau et sur le bord du bassin à 13h20 max en train de dégréer les blocs.<br>
    On rend tout le matériel et on note ses paramètres et seulement après on débriefe.
  </li>
  <li>
    Pour rappel il faut respecter rigoureusement le niveau de difficulté des exercices à faire réaliser contenus dans la fiche programme concernant sa palanquée.<br>
    Il est possible d'éventuellement si nécessaire diminuer ce niveau de difficulté mais en aucun cas l’augmenté.<br>
    Dans le cas où le plongeur réussi ses exercices avec aise tu peux me suggérer les évolutions par mail après fosse.<br>
    Par exemple, ne pas faire enlever complètement le masque, que ce soit pour les débutants que pour les confirmés.
  </li>
  <li>
    Je ne souhaite pas que l’on fasse travailler les élèves entre eux, d’autant quand ils sont débutants.<br>
    Les pannes d’air se travaillent entre moniteur et élèves !<br>
    Les remontées se travailles entre moniteurs et élèves les autres suivent.
  </li>
  <li>
    Ne pas demander non plus aux plongeurs d’enlever les palmes sous l’eau.<br>
    Je ne vois pas l’utilité pédagogique (hors MFT) avec une prise de risque inutile.
  </li>
</ol>
<p>Je te remercie donc par avance de faire en sorte de bien respecter ces consignes.</p>
<p>Pour finir et comme d’habitude je compte sur ton retour lorsque tu recevras le lien d'évaluation afin d’assurer le suivi des élèves.</p>
<p>Bises et bonne fosse ...</p>"""


def _is_sortie(seance):
    return seance.type == Seance.TYPE_SORTIE


def _detail_route_name_for_seance(seance):
    return 'sortie_detail' if _is_sortie(seance) else 'seance_detail'


def _list_route_name_for_seance(seance):
    return 'sortie_list' if _is_sortie(seance) else 'seance_list'

# Vues d'accueil et de navigation
@login_required
def dashboard(request):
    # Vérifier les permissions d'accès au dashboard
    if not can_access_dashboard(request.user):
        if is_voyage(request.user):
            return redirect('adherent_list')
        if is_eleve_restreint(request.user):
            return redirect_eleve_home(request.user)
        return redirect('login')
    """Tableau de bord principal"""
    from .utils import is_codir, is_codir_eleve, is_codir_encadrant
    
    context = {
        'total_adherents': Adherent.objects.filter(type_personne='adherent').count(),
        'total_seances': Seance.objects.filter(type=Seance.TYPE_SEANCE).count(),
        'total_sorties': Seance.objects.filter(type=Seance.TYPE_SORTIE).count(),
        'total_palanquees': Palanquee.objects.count(),
        'seances_recentes': Seance.objects.filter(type=Seance.TYPE_SEANCE)[:5],
        'palanquees_recentes': Palanquee.objects.select_related('seance', 'section').prefetch_related('eleves')[:5],
        'adherents_eleves': Adherent.objects.filter(type_personne='adherent', statut='eleve').count(),
        'adherents_encadrants': Adherent.objects.filter(type_personne='adherent', statut='encadrant').count(),
        'is_codir': is_codir(request.user),
        'is_codir_eleve': is_codir_eleve(request.user),
        'is_codir_encadrant': is_codir_encadrant(request.user),
    }
    # Ajout des alertes CACI
    from datetime import timedelta
    today = timezone.now().date()
    adherents_caci = Adherent.objects.filter(
        Q(type_personne='adherent') |
        (Q(type_personne='non_adherent') & ~Q(niveau='debutant'))
    )
    avec_fichier_caci = (
        Q(caci_fichier__isnull=False) & ~Q(caci_fichier='')
        | Q(ancien_adherent__caci_fichier__isnull=False) & ~Q(ancien_adherent__caci_fichier='')
    )
    context['adherents_sans_caci'] = adherents_caci.exclude(avec_fichier_caci)
    context['adherents_caci_expire'] = adherents_caci.filter(date_delivrance_caci__isnull=False, date_delivrance_caci__lt=today - timedelta(days=365),actif=True)
    context['adherents_caci_bientot'] = adherents_caci.filter(date_delivrance_caci__isnull=False, date_delivrance_caci__gte=today - timedelta(days=365), date_delivrance_caci__lte=today - timedelta(days=335),actif=True)
    context['adherents_caci_non_valide'] = adherents_caci.filter(
        Q(caci_fichier__isnull=False) & ~Q(caci_fichier='')
        | Q(ancien_adherent__caci_fichier__isnull=False) & ~Q(ancien_adherent__caci_fichier='')
    ).filter(caci_valide=False)
    # Bloc dernières palanquées évaluées (par encadrant)
    # On récupère les palanquées qui ont au moins une évaluation_exercice
    palanquees_evaluees_ids = (
        EvaluationExercice.objects.values_list('palanquee_id', flat=True).distinct()
    )
    palanquees_evaluees = (
        Palanquee.objects.filter(id__in=palanquees_evaluees_ids, encadrant__isnull=False)
        .select_related('seance', 'encadrant')
        .prefetch_related('eleves')
        .order_by('-seance__date', '-id')
        .distinct()
    )[:10]
    context['dernieres_palanquees_evaluees'] = palanquees_evaluees
    # Lien vers la page toutes les évaluations (à créer)
    context['url_toutes_evaluations'] = '/evaluations/'
    return render(request, 'gestion/dashboard.html', context)

# Vues pour les adhérents
@method_decorator(login_required, name='dispatch')
class AdherentListView(LoginRequiredMixin, ListView):
    model = Adherent
    template_name = 'gestion/adherent_list.html'
    context_object_name = 'adherents'
    # paginate_by = 20  # Pagination supprimée pour afficher tous les adhérents
    
    def get(self, request, *args, **kwargs):
        # Vérifier les permissions d'accès
        if not peut_consulter_adherents(request.user):
            return redirect('login')
        return super().get(request, *args, **kwargs)
    
    def get_queryset(self):
        queryset = Adherent.objects.all()
        if est_voyage_seul(self.request.user):
            queryset = queryset.filter(type_personne='adherent')
        q = self.request.GET.get('q')
        if q:
            queryset = queryset.filter(
                Q(nom__icontains=q) | Q(prenom__icontains=q) | Q(email__icontains=q)
            )
        sort = self.request.GET.get('sort', 'nom')
        order = self.request.GET.get('order', 'asc')
        valid_sorts = ['nom', 'prenom', 'email', 'niveau', 'statut', 'date_delivrance_caci', 'telephone']
        if sort not in valid_sorts:
            sort = 'nom'
        if order == 'desc':
            sort = '-' + sort
        queryset = queryset.order_by(sort, 'prenom' if sort.lstrip('-') == 'nom' else 'nom')
        # Ajout du statut CACI pour affichage
        from datetime import timedelta
        from django.utils import timezone
        today = timezone.now().date()
        adherents = list(queryset)
        for a in adherents:
            if a.date_delivrance_caci:
                expiration = a.date_delivrance_caci + timedelta(days=365)
                if expiration < today:
                    a.caci_status = 'expired'
                elif (expiration - today).days < 30:
                    a.caci_status = 'soon'
                else:
                    a.caci_status = ''
            else:
                a.caci_status = ''
        return adherents

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from .utils import is_codir, is_codir_eleve, is_codir_encadrant
        
        adherents = context['adherents']
        context['adherents_adherents'] = [a for a in adherents if a.type_personne == 'adherent']
        context['adherents_non_adherents'] = [a for a in adherents if a.type_personne == 'non_adherent' and bool(a.actif)]
        context['adherents_non_adherents_desactives'] = [a for a in adherents if a.type_personne == 'non_adherent' and not bool(a.actif)]
        context['is_codir'] = is_codir(self.request.user)
        context['is_codir_eleve'] = is_codir_eleve(self.request.user)
        context['is_codir_encadrant'] = is_codir_encadrant(self.request.user)
        return context

class AdherentDetailView(LoginRequiredMixin, DetailView):
    model = Adherent
    template_name = 'gestion/adherent_detail.html'
    context_object_name = 'adherent'

    def get(self, request, *args, **kwargs):
        if not peut_acceder_fiche_adherent(request.user, kwargs.get('pk')):
            if is_voyage(request.user):
                return redirect('adherent_list')
            if is_eleve_restreint(request.user):
                return redirect_eleve_home(request.user)
            if request.user.groups.filter(name='encadrant').exists():
                return redirect('eleve_list')
            return redirect('login')
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from .utils import is_codir, is_codir_eleve, is_codir_encadrant

        context['today'] = timezone.now().date()
        # Ajout : séances où l'adhérent est inscrit
        from .models import InscriptionSeance
        seances_inscrit = (
            InscriptionSeance.objects
            .filter(personne=self.object)
            .select_related('seance')
            .order_by('-seance__date')
        )
        context['seances_inscrit'] = [ins.seance for ins in seances_inscrit]
        context['is_codir'] = is_codir(self.request.user)
        context['is_codir_eleve'] = is_codir_eleve(self.request.user)
        context['is_codir_encadrant'] = is_codir_encadrant(self.request.user)
        context['is_eleve_restreint'] = is_eleve_restreint(self.request.user)
        context['est_ma_fiche'] = is_ma_fiche(self.request.user, self.object.pk)
        context['peut_modifier_cette_fiche'] = peut_modifier_fiche_adherent(
            self.request.user, self.object.pk
        )
        context['formulaire_restreint'] = formulaire_fiche_restreint(
            self.request.user, self.object.pk
        )
        context['peut_supprimer_fiche'] = (
            self.request.user.is_superuser
            or self.request.user.groups.filter(name='admin').exists()
        )
        return context

@method_decorator(group_required('admin'), name='dispatch')
class AdherentCreateView(LoginRequiredMixin, CreateView):
    model = Adherent
    form_class = AdherentForm
    template_name = 'gestion/adherent_form.html'
    success_url = reverse_lazy('adherent_list')

class AdherentUpdateView(LoginRequiredMixin, UpdateView):
    model = Adherent
    form_class = AdherentForm
    template_name = 'gestion/adherent_form.html'
    success_url = reverse_lazy('adherent_list')

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        self.object = self.get_object()
        if peut_modifier_fiche_adherent(request.user, self.object.id):
            return super().dispatch(request, *args, **kwargs)
        if is_eleve_restreint(request.user):
            return redirect_eleve_home(request.user)
        if peut_acceder_fiche_adherent(request.user, self.object.id):
            return redirect('adherent_detail', pk=self.object.pk)
        if request.user.groups.filter(name='encadrant').exists():
            return redirect('eleve_list')
        return redirect('login')

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['for_eleve'] = formulaire_fiche_restreint(self.request.user, self.object.pk)
        return kwargs

    def form_valid(self, form):
        """
        Un nouveau fichier CACI (ou une date de délivrance modifiée)
        sur auto-édition doit repasser en « à valider » sur le dashboard.
        """
        if formulaire_fiche_restreint(self.request.user, self.object.pk):
            nouveau_fichier = bool(form.cleaned_data.get('caci_fichier'))
            date_modifiee = False
            if self.object and self.object.pk and 'date_delivrance_caci' in form.cleaned_data:
                date_modifiee = (
                    form.cleaned_data.get('date_delivrance_caci') != self.object.date_delivrance_caci
                )
            if nouveau_fichier or date_modifiee:
                form.instance.caci_valide = False

        return super().form_valid(form)

    def get_success_url(self):
        if formulaire_fiche_restreint(self.request.user, self.object.pk):
            return reverse_lazy('adherent_detail', kwargs={'pk': self.object.pk})
        return reverse_lazy('adherent_list')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        restreint = formulaire_fiche_restreint(self.request.user, self.object.pk)
        context['is_eleve_restreint'] = is_eleve_restreint(self.request.user)
        context['formulaire_restreint'] = restreint
        context['est_ma_fiche'] = is_ma_fiche(self.request.user, self.object.pk)
        return context

@method_decorator(group_required('admin'), name='dispatch')
class AdherentDeleteView(LoginRequiredMixin, DeleteView):
    model = Adherent
    template_name = 'gestion/adherent_confirm_delete.html'
    success_url = reverse_lazy('adherent_list')

# Vues pour les élèves
class EleveListView(LoginRequiredMixin, ListView):
    model = Adherent
    template_name = 'gestion/eleve_list.html'
    context_object_name = 'eleves'
    # paginate_by = 20  # Pagination supprimée pour afficher tous les élèves
    
    def get(self, request, *args, **kwargs):
        # Vérifier les permissions d'accès : dashboard OU encadrant
        from .utils import can_access_dashboard
        is_encadrant = request.user.groups.filter(name='encadrant').exists()
        if not can_access_dashboard(request.user) and not is_encadrant:
            return redirect('login')
        return super().get(request, *args, **kwargs)
    
    def get_queryset(self):
        queryset = Adherent.objects.filter(statut='eleve').order_by('nom', 'prenom')
        q = self.request.GET.get('q')
        if q:
            queryset = queryset.filter(
                Q(nom__icontains=q) | Q(prenom__icontains=q) | Q(email__icontains=q)
            )
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from .utils import is_codir, is_codir_eleve, is_codir_encadrant
        
        eleves = context['eleves']
        context['eleves_adherents'] = [e for e in eleves if e.type_personne == 'adherent']
        context['eleves_non_adherents'] = [e for e in eleves if e.type_personne == 'non_adherent']
        context['is_codir'] = is_codir(self.request.user)
        context['is_codir_eleve'] = is_codir_eleve(self.request.user)
        context['is_codir_encadrant'] = is_codir_encadrant(self.request.user)
        return context

#@method_decorator(group_required('admin'), name='dispatch')
class EncadrantListView(LoginRequiredMixin, ListView):
    model = Adherent
    template_name = 'gestion/encadrant_list.html'
    context_object_name = 'encadrants'
   
    # paginate_by = 20  # Pagination supprimée pour afficher tous les encadrants
    def get(self, request, *args, **kwargs):
        # Vérifier les permissions d'accès
        from .utils import can_access_dashboard
        if not can_access_dashboard(request.user):
            return redirect('login')
        return super().get(request, *args, **kwargs)
    def get_queryset(self):
        
        queryset = Adherent.objects.filter(statut='encadrant').order_by('nom', 'prenom')
        q = self.request.GET.get('q')
        if q:
            queryset = queryset.filter(
                Q(nom__icontains=q) | Q(prenom__icontains=q) | Q(email__icontains=q)
            )
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        encadrants = context['encadrants']
        context['encadrants_adherents'] = [e for e in encadrants if e.type_personne == 'adherent']
        context['encadrants_non_adherents'] = [e for e in encadrants if e.type_personne == 'non_adherent']
        return context

# Vues pour les sections
@method_decorator(group_required('admin'), name='dispatch')
class SectionListView(LoginRequiredMixin, ListView):
    model = Section
    template_name = 'gestion/section_list.html'
    context_object_name = 'sections'

@method_decorator(group_required('admin'), name='dispatch')
class SectionDetailView(LoginRequiredMixin, DetailView):
    model = Section
    template_name = 'gestion/section_detail.html'
    context_object_name = 'section'

@method_decorator(group_required('admin'), name='dispatch')
class SectionCreateView(LoginRequiredMixin, CreateView):
    model = Section
    form_class = SectionForm
    template_name = 'gestion/section_form.html'
    success_url = reverse_lazy('section_list')

@method_decorator(group_required('admin'), name='dispatch')
class SectionUpdateView(LoginRequiredMixin, UpdateView):
    model = Section
    form_class = SectionForm
    template_name = 'gestion/section_form.html'
    success_url = reverse_lazy('section_list')

@method_decorator(group_required('admin'), name='dispatch')
class SectionDeleteView(LoginRequiredMixin, DeleteView):
    model = Section
    template_name = 'gestion/section_confirm_delete.html'
    success_url = reverse_lazy('section_list')

# Vues pour les compétences
@method_decorator(group_required('admin'), name='dispatch')
class CompetenceListView(LoginRequiredMixin, ListView):
    model = Competence
    template_name = 'gestion/competence_list.html'
    context_object_name = 'competences'
    
    def get_queryset(self):
        queryset = Competence.objects.select_related('section')
        section_id = self.request.GET.get('section')
        if section_id:
            queryset = queryset.filter(section_id=section_id)
        return queryset
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['sections'] = Section.objects.all()
        return context

@method_decorator(group_required('admin'), name='dispatch')
class CompetenceCreateView(LoginRequiredMixin, CreateView):
    model = Competence
    form_class = CompetenceForm
    template_name = 'gestion/competence_form.html'
    success_url = reverse_lazy('competence_list')

@method_decorator(group_required('admin'), name='dispatch')
class CompetenceUpdateView(LoginRequiredMixin, UpdateView):
    model = Competence
    form_class = CompetenceForm
    template_name = 'gestion/competence_form.html'
    success_url = reverse_lazy('competence_list')

@method_decorator(group_required('admin'), name='dispatch')
class CompetenceDeleteView(LoginRequiredMixin, DeleteView):
    model = Competence
    template_name = 'gestion/competence_confirm_delete.html'
    success_url = reverse_lazy('competence_list')

@method_decorator(group_required('admin'), name='dispatch')
class CompetenceDetailView(LoginRequiredMixin, DetailView):
    model = Competence
    template_name = 'gestion/competence_detail.html'
    context_object_name = 'competence'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        competence = self.get_object()
        context['exercices_classiques'] = competence.exercices.filter(type=Exercice.TYPE_CLASSIQUE)
        context['exercices_evaluation'] = competence.exercices.filter(type=Exercice.TYPE_EVALUATION)
        return context

# Vues pour les groupes de compétences
@method_decorator(group_required('admin'), name='dispatch')
class GroupeCompetenceListView(LoginRequiredMixin, ListView):
    model = GroupeCompetence
    template_name = 'gestion/groupe_competence_list.html'
    context_object_name = 'groupes'

@method_decorator(group_required('admin'), name='dispatch')
class GroupeCompetenceCreateView(LoginRequiredMixin, CreateView):
    model = GroupeCompetence
    form_class = GroupeCompetenceForm
    template_name = 'gestion/groupe_competence_form.html'
    success_url = reverse_lazy('groupe_competence_list')

@method_decorator(group_required('admin'), name='dispatch')
class GroupeCompetenceUpdateView(LoginRequiredMixin, UpdateView):
    model = GroupeCompetence
    form_class = GroupeCompetenceForm
    template_name = 'gestion/groupe_competence_form.html'
    success_url = reverse_lazy('groupe_competence_list')

@method_decorator(group_required('admin'), name='dispatch')
class GroupeCompetenceDeleteView(LoginRequiredMixin, DeleteView):
    model = GroupeCompetence
    template_name = 'gestion/groupe_competence_confirm_delete.html'
    success_url = reverse_lazy('groupe_competence_list')

@method_decorator(group_required('admin'), name='dispatch')
class GroupeCompetenceDetailView(LoginRequiredMixin, DetailView):
    model = GroupeCompetence
    template_name = 'gestion/groupe_competence_detail.html'
    context_object_name = 'groupe'


@login_required
@group_required('admin')
def exporter_groupes_competences_pdf(request):
    """Export PDF de synthèse des groupes avec exercices classiques."""
    return _export_groupes_competences_pdf_by_type(exercice_type=Exercice.TYPE_CLASSIQUE)


@login_required
@group_required('admin')
def exporter_groupes_competences_evaluation_pdf(request):
    """Export PDF de synthèse des groupes avec exercices d'évaluation."""
    return _export_groupes_competences_pdf_by_type(exercice_type=Exercice.TYPE_EVALUATION)


def _export_groupes_competences_pdf_by_type(exercice_type):
    groupes = (
        GroupeCompetence.objects
        .select_related('section')
        .prefetch_related('competences__exercices')
        .order_by('section__nom', 'intitule')
    )

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=1.5 * cm,
        rightMargin=1.5 * cm,
        topMargin=1.5 * cm,
        bottomMargin=1.5 * cm,
    )
    elements = []
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        'groupesTitle',
        parent=styles['Heading1'],
        fontSize=14,
        spaceAfter=10,
        alignment=TA_LEFT,
    )
    group_style = ParagraphStyle(
        'groupesGroup',
        parent=styles['Heading2'],
        fontSize=11,
        spaceBefore=10,
        spaceAfter=4,
    )
    competence_style = ParagraphStyle(
        'groupesCompetence',
        parent=styles['Normal'],
        fontSize=10,
        leftIndent=12,
        spaceBefore=4,
        spaceAfter=2,
    )
    exercice_style = ParagraphStyle(
        'groupesExercice',
        parent=styles['Normal'],
        fontSize=9,
        leftIndent=26,
        spaceAfter=1,
    )

    titre = (
        "Synthèse groupes de compétences - Exercices d'évaluation"
        if exercice_type == Exercice.TYPE_EVALUATION
        else "Synthèse groupes de compétences - Exercices classiques"
    )
    elements.append(Paragraph(titre, title_style))
    elements.append(Paragraph(f"Généré le {timezone.now().strftime('%d/%m/%Y à %H:%M')}", styles['Normal']))
    elements.append(Spacer(1, 8))

    type_label = "d'évaluation" if exercice_type == Exercice.TYPE_EVALUATION else "classiques"

    for groupe in groupes:
        elements.append(
            Paragraph(
                f"<b>{groupe.section.get_nom_display()}</b> - {groupe.intitule}",
                group_style,
            )
        )
        competences = list(groupe.competences.all().order_by('nom'))
        if not competences:
            elements.append(Paragraph("Aucune compétence liée.", competence_style))
            continue

        for competence in competences:
            elements.append(Paragraph(f"- <b>{competence.nom}</b>", competence_style))
            exercices = list(competence.exercices.filter(type=exercice_type).order_by('nom'))
            if not exercices:
                elements.append(Paragraph(f"Aucun exercice {type_label}.", exercice_style))
                continue
            for exercice in exercices:
                elements.append(Paragraph(f"• {exercice.nom}", exercice_style))

    doc.build(elements)
    buffer.seek(0)

    filename = (
        "synthese_groupes_competences_exercices_evaluation.pdf"
        if exercice_type == Exercice.TYPE_EVALUATION
        else "synthese_groupes_competences_exercices_classiques.pdf"
    )
    response = HttpResponse(buffer, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename=\"{filename}\"'
    return response

# Vues pour les séances
@method_decorator(group_required('admin'), name='dispatch')
class SeanceListView(LoginRequiredMixin, ListView):
    model = Seance
    template_name = 'gestion/seance_list.html'
    context_object_name = 'seances'
    paginate_by = 10
    seance_type = Seance.TYPE_SEANCE
    
    def get_queryset(self):
        queryset = Seance.objects.filter(type=self.seance_type).prefetch_related('palanques')
        date_debut = self.request.GET.get('date_debut')
        date_fin = self.request.GET.get('date_fin')
        
        if date_debut:
            queryset = queryset.filter(date__gte=date_debut)
        if date_fin:
            queryset = queryset.filter(date__lte=date_fin)
            
        return queryset
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        is_sortie = self.seance_type == Seance.TYPE_SORTIE
        context['is_sortie'] = is_sortie
        context['titre_page'] = 'Sorties' if is_sortie else 'Séances'
        context['action_create_label'] = 'Nouvelle sortie' if is_sortie else 'Nouvelle séance'
        context['list_url_name'] = 'sortie_list' if is_sortie else 'seance_list'
        context['create_url_name'] = 'sortie_create' if is_sortie else 'seance_create'
        context['detail_url_name'] = 'sortie_detail' if is_sortie else 'seance_detail'
        context['update_url_name'] = 'sortie_update' if is_sortie else 'seance_update'
        context['delete_url_name'] = 'sortie_delete' if is_sortie else 'seance_delete'
        context['show_export_participations'] = not is_sortie
        return context


@method_decorator(group_required('admin'), name='dispatch')
class SortieListView(SeanceListView):
    seance_type = Seance.TYPE_SORTIE

@method_decorator(group_required('admin'), name='dispatch')
class SeanceDetailView(LoginRequiredMixin, DetailView):
    model = Seance
    template_name = 'gestion/seance_detail.html'
    context_object_name = 'seance'
    seance_type = Seance.TYPE_SEANCE

    def get_queryset(self):
        return Seance.objects.filter(type=self.seance_type)
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        seance = self.get_object()
        is_sortie = seance.type == Seance.TYPE_SORTIE
        palanquees_qs = seance.palanques.select_related('section', 'encadrant').prefetch_related('eleves', 'competences')
        context['palanquees'] = palanquees_qs
        # Ajouter toutes les séances pour la liste déroulante de duplication
        context['toutes_seances'] = Seance.objects.filter(type=seance.type).order_by('-date', 'lieu')
        # Ajout pour affichage des inscrits et du covoiturage
        inscriptions = seance.inscriptions.select_related('personne').order_by(
            'personne__nom', 'personne__prenom'
        )
        # Ajout de la propriété is_adherent pour chaque inscription
        for ins in inscriptions:
            ins.is_adherent = getattr(ins.personne, 'type_personne', None) == 'adherent'
        inscrits_encadrants = [i for i in inscriptions if i.personne.statut == 'encadrant']
        inscrits_eleves = [i for i in inscriptions if i.personne.statut == 'eleve']
        inscrits_non_adherents = [i for i in inscriptions if i.personne.type_personne == 'non_adherent']
        context['inscrits_encadrants'] = inscrits_encadrants
        context['inscrits_eleves'] = inscrits_eleves
        context['inscrits_non_adherents'] = inscrits_non_adherents
        context['nb_total_inscrits'] = len(inscriptions)
        context['nb_encadrants'] = len(inscrits_encadrants)
        context['nb_eleves'] = len(inscrits_eleves)
        liste_attente = seance.liste_attente.select_related('personne').all()
        for attente in liste_attente:
            attente.is_adherent = getattr(attente.personne, 'type_personne', None) == 'adherent'
        context['liste_attente'] = liste_attente
        context['nb_liste_attente'] = len(liste_attente)
        context['covoiturage_propose'] = [i for i in inscriptions if i.covoiturage == 'propose']
        context['covoiturage_besoin'] = [i for i in inscriptions if i.covoiturage == 'besoin']
        # Ajouter toutes les séances pour la liste déroulante de duplication
        context['toutes_seances'] = Seance.objects.filter(type=seance.type).order_by('-date', 'lieu')
        context['is_sortie'] = is_sortie
        context['titre_objet'] = 'Sortie' if is_sortie else 'Séance'
        context['titre_objet_du'] = 'Sortie du' if is_sortie else 'Séance du'
        context['list_url_name'] = 'sortie_list' if is_sortie else 'seance_list'
        context['update_url_name'] = 'sortie_update' if is_sortie else 'seance_update'
        context['delete_url_name'] = 'sortie_delete' if is_sortie else 'seance_delete'
        context['detail_url_name'] = 'sortie_detail' if is_sortie else 'seance_detail'
        context['create_palanquees_url_name'] = 'sortie_creer_palanquees' if is_sortie else 'creer_palanquees'
        context['fiche_securite_url_name'] = 'sortie_generer_fiche_securite_excel' if is_sortie else 'generer_fiche_securite_excel'
        context['admin_inscription_url_name'] = 'sortie_admin_inscription_seance' if is_sortie else 'admin_inscription_seance'
        context['envoyer_pdf_url_name'] = 'sortie_envoyer_pdf_palanquees_encadrants' if is_sortie else 'envoyer_pdf_palanquees_encadrants'
        context['envoyer_liens_evaluation_url_name'] = 'sortie_envoyer_liens_evaluation_encadrants' if is_sortie else 'envoyer_liens_evaluation_encadrants'
        context['export_dest_eval_url_name'] = 'sortie_exporter_destinataires_evaluation_excel' if is_sortie else 'exporter_destinataires_evaluation_excel'
        context['export_dest_pdf_url_name'] = 'sortie_exporter_destinataires_pdf_excel' if is_sortie else 'exporter_destinataires_pdf_excel'
        context['export_inscrits_url_name'] = 'sortie_exporter_inscrits_seance_excel' if is_sortie else 'exporter_inscrits_seance_excel'
        context['changer_role_url_name'] = 'sortie_changer_role_inscription_seance' if is_sortie else 'changer_role_inscription_seance'
        context['evaluations_sortie_url_name'] = 'sortie_evaluations' if is_sortie else ''
        context['dupliquer_inscrits_sortie_url_name'] = 'dupliquer_inscrits_sortie' if is_sortie else ''
        context['dupliquer_inscrits_palanquees_sortie_url_name'] = 'dupliquer_inscrits_palanquees_sortie' if is_sortie else ''
        context['programmes_palanquees_pdf_url_name'] = 'sortie_programmes_palanquees_pdf' if is_sortie else ''
        if is_sortie:
            context['sorties_sources_duplication'] = Seance.objects.filter(
                type=Seance.TYPE_SORTIE
            ).exclude(pk=seance.pk).order_by('-date', 'lieu')
        # Récupérer la liste des destinataires depuis la session (si disponible)
        if 'destinataires_invitation_envoyes' in self.request.session:
            context['destinataires_invitation_envoyes'] = self.request.session.pop('destinataires_invitation_envoyes')
        # Récupérer la liste des destinataires des liens d'évaluation depuis la session
        if 'destinataires_evaluation_envoyes' in self.request.session:
            context['destinataires_evaluation_envoyes'] = self.request.session.pop('destinataires_evaluation_envoyes')
        # Récupérer la liste des destinataires des PDF encadrants depuis la session
        if 'destinataires_pdf_envoyes' in self.request.session:
            context['destinataires_pdf_envoyes'] = self.request.session.pop('destinataires_pdf_envoyes')
        # Récupérer la liste des destinataires du covoiturage depuis la session
        if 'destinataires_covoiturage_envoyes' in self.request.session:
            context['destinataires_covoiturage_envoyes'] = self.request.session.pop('destinataires_covoiturage_envoyes')
        return context


@method_decorator(group_required('admin'), name='dispatch')
class SortieDetailView(SeanceDetailView):
    seance_type = Seance.TYPE_SORTIE

@method_decorator(group_required('admin'), name='dispatch')
class SeanceCreateView(LoginRequiredMixin, CreateView):
    model = Seance
    form_class = SeanceForm
    template_name = 'gestion/seance_form.html'
    success_url = reverse_lazy('seance_list')
    seance_type = Seance.TYPE_SEANCE

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['seance_type'] = self.seance_type
        return kwargs

    def form_valid(self, form):
        form.instance.type = self.seance_type
        return super().form_valid(form)

    def get_success_url(self):
        return reverse_lazy('sortie_list' if self.seance_type == Seance.TYPE_SORTIE else 'seance_list')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        is_sortie = self.seance_type == Seance.TYPE_SORTIE
        context['is_sortie'] = is_sortie
        context['list_url_name'] = 'sortie_list' if is_sortie else 'seance_list'
        context['titre_formulaire'] = 'sortie' if is_sortie else 'séance'
        return context


@method_decorator(group_required('admin'), name='dispatch')
class SortieCreateView(SeanceCreateView):
    seance_type = Seance.TYPE_SORTIE

@method_decorator(group_required('admin'), name='dispatch')
class SeanceUpdateView(LoginRequiredMixin, UpdateView):
    model = Seance
    form_class = SeanceForm
    template_name = 'gestion/seance_form.html'
    success_url = reverse_lazy('seance_list')
    seance_type = Seance.TYPE_SEANCE

    def get_queryset(self):
        return Seance.objects.filter(type=self.seance_type)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['seance_type'] = self.seance_type
        return kwargs

    def get_success_url(self):
        return reverse_lazy('sortie_list' if self.seance_type == Seance.TYPE_SORTIE else 'seance_list')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        is_sortie = self.seance_type == Seance.TYPE_SORTIE
        context['is_sortie'] = is_sortie
        context['list_url_name'] = 'sortie_list' if is_sortie else 'seance_list'
        context['titre_formulaire'] = 'sortie' if is_sortie else 'séance'
        return context


@method_decorator(group_required('admin'), name='dispatch')
class SortieUpdateView(SeanceUpdateView):
    seance_type = Seance.TYPE_SORTIE

@method_decorator(group_required('admin'), name='dispatch')
class SeanceDeleteView(LoginRequiredMixin, DeleteView):
    model = Seance
    template_name = 'gestion/seance_confirm_delete.html'
    success_url = reverse_lazy('seance_list')
    seance_type = Seance.TYPE_SEANCE

    def get_queryset(self):
        return Seance.objects.filter(type=self.seance_type)

    def get_success_url(self):
        return reverse_lazy('sortie_list' if self.seance_type == Seance.TYPE_SORTIE else 'seance_list')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        is_sortie = self.seance_type == Seance.TYPE_SORTIE
        context['is_sortie'] = is_sortie
        context['detail_url_name'] = 'sortie_detail' if is_sortie else 'seance_detail'
        context['titre_objet'] = 'sortie' if is_sortie else 'séance'
        return context


@method_decorator(group_required('admin'), name='dispatch')
class SortieDeleteView(SeanceDeleteView):
    seance_type = Seance.TYPE_SORTIE

# Vues pour les évaluations
@login_required
def evaluation_detail(request, pk):
    """Voir le détail d'une évaluation"""
    evaluation = get_object_or_404(Evaluation, pk=pk)
    return render(request, 'gestion/evaluation_detail.html', {'evaluation': evaluation})

@login_required
def evaluation_update(request, pk):
    """Modifier une évaluation"""
    evaluation = get_object_or_404(Evaluation, pk=pk)
    
    if request.method == 'POST':
        form = EvaluationBulkForm(evaluation.palanquee, request.POST)
        if form.is_valid():
            # Sauvegarder l'évaluation
            note = form.cleaned_data.get(f'eval_{evaluation.eleve.id}_{evaluation.competence.id}')
            commentaire = form.cleaned_data.get(f'comment_{evaluation.eleve.id}_{evaluation.competence.id}')
            
            if note is not None:
                evaluation.note = note
                evaluation.commentaire = commentaire
                evaluation.save()
                messages.success(request, 'Évaluation mise à jour avec succès.')
                return redirect('palanquee_detail', pk=evaluation.palanquee.pk)
    else:
        form = EvaluationBulkForm(evaluation.palanquee)
    
    context = {
        'evaluation': evaluation,
        'form': form,
    }
    return render(request, 'gestion/evaluation_update.html', context)

@login_required
def evaluation_delete(request, pk):
    """Supprimer une évaluation"""
    evaluation = get_object_or_404(Evaluation, pk=pk)
    palanquee_pk = evaluation.palanquee.pk
    
    if request.method == 'POST':
        evaluation.delete()
        messages.success(request, 'Évaluation supprimée avec succès.')
        return redirect('palanquee_detail', pk=palanquee_pk)
    
    return render(request, 'gestion/evaluation_confirm_delete.html', {'evaluation': evaluation})

# Vues utilitaires
@login_required
def get_competences_section(request):
    """API pour récupérer les compétences d'une section (AJAX)"""
    section_id = request.GET.get('section_id')
    if section_id:
        competences = Competence.objects.filter(section_id=section_id).values('id', 'nom')
        return JsonResponse({'competences': list(competences)})
    return JsonResponse({'competences': []})

@login_required
def get_eleves_section(request):
    """API pour récupérer les élèves d'une section (AJAX)"""
    section_id = request.GET.get('section_id')
    if section_id:
        try:
            section = Section.objects.get(id=section_id)
            
            # D'abord, essayer de récupérer les élèves inscrits dans cette section
            eleves = Adherent.objects.filter(
                statut='eleve',
                sections=section
            ).values('id', 'nom', 'prenom').order_by('nom', 'prenom')
            
            # Si aucun élève n'est inscrit dans cette section, utiliser la logique de niveau
            if not eleves.exists():
                # Logique de filtrage des élèves selon la section (fallback)
                if section.nom == 'bapteme':
                    # Baptême : tous les élèves débutants
                    eleves = Adherent.objects.filter(
                        statut='eleve',
                        niveau='debutant'
                    ).values('id', 'nom', 'prenom').order_by('nom', 'prenom')
                elif section.nom == 'prepa_niveau1':
                    # Prépa Niveau 1 : débutants et niveau 1
                    eleves = Adherent.objects.filter(
                        statut='eleve',
                        niveau__in=['debutant', 'niveau1']
                    ).values('id', 'nom', 'prenom').order_by('nom', 'prenom')
                elif section.nom == 'prepa_niveau2':
                    # Prépa Niveau 2 : niveau 1 et niveau 2
                    eleves = Adherent.objects.filter(
                        statut='eleve',
                        niveau__in=['niveau1', 'niveau2']
                    ).values('id', 'nom', 'prenom').order_by('nom', 'prenom')
                elif section.nom == 'prepa_niveau3':
                    # Prépa Niveau 3 : niveau 2 et niveau 3
                    eleves = Adherent.objects.filter(
                        statut='eleve',
                        niveau__in=['niveau2', 'niveau3']
                    ).values('id', 'nom', 'prenom').order_by('nom', 'prenom')
                elif section.nom == 'prepa_niveau4':
                    # Prépa Niveau 4 : niveau 3
                    eleves = Adherent.objects.filter(
                        statut='eleve',
                        niveau='niveau3'
                    ).values('id', 'nom', 'prenom').order_by('nom', 'prenom')
                elif section.nom == 'niveau3':
                    # Niveau 3 : niveau 3
                    eleves = Adherent.objects.filter(
                        statut='eleve',
                        niveau='niveau3'
                    ).values('id', 'nom', 'prenom').order_by('nom', 'prenom')
                elif section.nom == 'niveau4':
                    # Niveau 4 : niveau 3 et plus
                    eleves = Adherent.objects.filter(
                        statut='eleve',
                        niveau__in=['niveau3', 'initiateur1', 'initiateur2', 'moniteur_federal1', 'moniteur_federal2']
                    ).values('id', 'nom', 'prenom').order_by('nom', 'prenom')
                elif section.nom == 'encadrant':
                    # Encadrant : initiateurs et moniteurs
                    eleves = Adherent.objects.filter(
                        statut='eleve',
                        niveau__in=['initiateur1', 'initiateur2', 'moniteur_federal1', 'moniteur_federal2']
                    ).values('id', 'nom', 'prenom').order_by('nom', 'prenom')
                else:
                    # Par défaut : tous les élèves
                    eleves = Adherent.objects.filter(
                        statut='eleve'
                    ).values('id', 'nom', 'prenom').order_by('nom', 'prenom')
            
            return JsonResponse({'eleves': list(eleves)})
        except Section.DoesNotExist:
            return JsonResponse({'eleves': []})
    return JsonResponse({'eleves': []})

@require_GET
def api_membres_app(request):
    q = request.GET.get('q', '').strip()
    membres = Adherent.objects.filter(type_personne='adherent')
    if q:
        membres = membres.filter(Q(nom__icontains=q) | Q(prenom__icontains=q))
    membres = membres.order_by('nom', 'prenom')
    data = [
        {
            'id': m.id,
            'nom': m.nom,
            'prenom': m.prenom,
            'niveau': m.get_niveau_display(),
            'sections': [s.get_nom_display() for s in m.sections.all()],
            'statut': m.get_statut_display(),
            'date_delivrance_caci': m.date_delivrance_caci.strftime('%d/%m/%Y') if m.date_delivrance_caci else '',
        }
        for m in membres
    ]
    return JsonResponse({'membres': data})

@require_GET
def api_recherche_non_membre(request):
    nom = request.GET.get('nom', '').strip()
    prenom = request.GET.get('prenom', '').strip()
    non_membres = Adherent.objects.filter(type_personne='non_adherent')
    if nom:
        non_membres = non_membres.filter(nom__icontains=nom)
    if prenom:
        non_membres = non_membres.filter(prenom__icontains=prenom)
    non_membres = non_membres.order_by('nom', 'prenom')
    results = []
    for nm in non_membres:
        results.append({
            'id': nm.id,
            'nom': nm.nom,
            'prenom': nm.prenom,
            'email': nm.email,
            'telephone': nm.telephone,
            'niveau': nm.niveau,
            'statut': nm.statut,
            'sections': [s.id for s in nm.sections.all()],
            'date_naissance': nm.date_naissance.strftime('%Y-%m-%d') if nm.date_naissance else '',
            'adresse': nm.adresse,
            'code_postal': nm.code_postal,
            'ville': nm.ville,
            'numero_licence': nm.numero_licence,
            'assurance': nm.assurance,
            'date_delivrance_caci': nm.date_delivrance_caci.strftime('%Y-%m-%d') if nm.date_delivrance_caci else '',
            'caci_fichier_url': nm.caci_fichier.url if nm.caci_fichier else '',
        })
    return JsonResponse({'results': results})

@require_GET
def api_liste_non_adherents_actifs(request):
    """API pour récupérer la liste de tous les non-adhérents actifs (pour liste déroulante)"""
    non_membres = Adherent.objects.filter(
        type_personne='non_adherent',
        actif=True
    ).order_by('nom', 'prenom')
    results = []
    for nm in non_membres:
        results.append({
            'id': nm.id,
            'nom': nm.nom,
            'prenom': nm.prenom,
            'nom_complet': f"{nm.nom} {nm.prenom}",
        })
    return JsonResponse({'non_adherents': results})

@require_GET
def api_details_non_adherent(request, adherent_id):
    """API pour récupérer les détails complets d'un non-adhérent par son ID"""
    try:
        nm = Adherent.objects.get(id=adherent_id, type_personne='non_adherent')
        # Gérer l'URL du fichier CACI de manière sécurisée
        caci_fichier_url = ''
        if nm.caci_fichier:
            try:
                caci_fichier_url = nm.caci_fichier.url
            except (ValueError, AttributeError):
                # Le fichier n'existe pas ou n'est pas accessible
                caci_fichier_url = ''
        
        data = {
            'id': nm.id,
            'nom': nm.nom,
            'prenom': nm.prenom,
            'email': nm.email,
            'telephone': nm.telephone,
            'niveau': nm.niveau,
            'statut': nm.statut,
            'sections': [s.id for s in nm.sections.all()],
            'date_naissance': nm.date_naissance.strftime('%Y-%m-%d') if nm.date_naissance else '',
            'adresse': nm.adresse or '',
            'code_postal': nm.code_postal or '',
            'ville': nm.ville or '',
            'numero_licence': nm.numero_licence or '',
            'assurance': nm.assurance or '',
            'date_delivrance_caci': nm.date_delivrance_caci.strftime('%Y-%m-%d') if nm.date_delivrance_caci else '',
            'caci_fichier_url': caci_fichier_url,
        }
        return JsonResponse({'success': True, 'data': data})
    except Adherent.DoesNotExist:
        return JsonResponse({'success': False, 'error': 'Non-adhérent non trouvé'}, status=404)
    except Exception as e:
        return JsonResponse({'success': False, 'error': f'Erreur serveur: {str(e)}'}, status=500)

# Vues pour l'import Excel
@login_required
def import_adherents_excel(request):
    """Import en masse d'adhérents depuis un fichier Excel"""
    if request.method == 'POST':
        if 'excel_file' in request.FILES:
            excel_file = request.FILES['excel_file']
            
            # Vérifier l'extension du fichier
            if not excel_file.name.endswith(('.xlsx', '.xls')):
                messages.error(request, 'Veuillez sélectionner un fichier Excel (.xlsx ou .xls)')
                return render(request, 'gestion/import_adherents_excel.html')
            
            try:
                import pandas as pd
                from datetime import datetime
                import re
                
                # Lire le fichier Excel
                if excel_file.name.endswith('.xlsx'):
                    df = pd.read_excel(excel_file, engine='openpyxl')
                else:
                    df = pd.read_excel(excel_file, engine='xlrd')
                
                # --- Ajout des nouveaux champs dans l'import ---
                required_columns = ['nom', 'prenom', 'date_naissance', 'adresse', 'code_postal', 'ville', 'email', 
                                  'telephone', 'numero_licence', 'assurance', 'date_delivrance_caci', 'niveau', 'statut']
                missing_columns = [col for col in required_columns if col not in df.columns]
                
                if missing_columns:
                    messages.error(request, f'Colonnes manquantes dans le fichier : {", ".join(missing_columns)}')
                    return render(request, 'gestion/import_adherents_excel.html')
                
                # Valeurs autorisées pour la validation
                niveaux_valides = [c[0] for c in Adherent.NIVEAUX_CHOICES]
                statuts_valides = [c[0] for c in Adherent.STATUT_CHOICES]
                assurances_valides = [c[0] for c in Adherent.ASSURANCE_CHOICES]
                
                # Traitement des données
                success_count = 0
                error_count = 0
                errors = []
                imported_adherents = []
                
                for index, row in df.iterrows():
                    try:
                        # Nettoyer les données
                        nom = str(row['nom']).strip() if pd.notna(row['nom']) else ''
                        prenom = str(row['prenom']).strip() if pd.notna(row['prenom']) else ''
                        email = str(row['email']).strip() if pd.notna(row['email']) else ''
                        numero_licence = str(row['numero_licence']).strip() if pd.notna(row['numero_licence']) else ''
                        assurance = str(row['assurance']).strip() if pd.notna(row['assurance']) else ''
                        code_postal = str(row['code_postal']).strip() if pd.notna(row['code_postal']) else ''
                        ville = str(row['ville']).strip() if pd.notna(row['ville']) else ''
                        
                        # Vérifier les champs obligatoires
                        if not nom or not prenom or not email:
                            errors.append(f"Ligne {index + 2}: nom, prénom et email sont obligatoires")
                            error_count += 1
                            continue
                        
                        # Vérifier si l'adhérent existe déjà (email OU nom+prénom)
                        if Adherent.objects.filter(email=email).exists():
                            errors.append(f"Ligne {index + 2}: l'email {email} existe déjà")
                            error_count += 1
                            continue
                        
                        if Adherent.objects.filter(nom=nom, prenom=prenom).exists():
                            errors.append(f"Ligne {index + 2}: l'adhérent {nom} {prenom} existe déjà")
                            error_count += 1
                            continue
                        
                        # Validation du format des dates (DD/MM/YYYY uniquement)
                        date_naissance = None
                        date_delivrance_caci = None
                        
                        # Validation date de naissance
                        if pd.notna(row['date_naissance']):
                            date_str = str(row['date_naissance']).strip()
                            if re.match(r'^\d{2}/\d{2}/\d{4}$', date_str):
                                try:
                                    date_naissance = datetime.strptime(date_str, '%d/%m/%Y').date()
                                except ValueError:
                                    errors.append(f"Ligne {index + 2}: date de naissance '{date_str}' invalide (format DD/MM/YYYY attendu)")
                                    error_count += 1
                                    continue
                            else:
                                errors.append(f"Ligne {index + 2}: date de naissance '{date_str}' format incorrect (DD/MM/YYYY attendu)")
                                error_count += 1
                                continue
                        else:
                            date_naissance = datetime.now().date()
                        
                        # Validation date fin validité CACI
                        if pd.notna(row['date_delivrance_caci']):
                            date_str = str(row['date_delivrance_caci']).strip()
                            if re.match(r'^\d{2}/\d{2}/\d{4}$', date_str):
                                try:
                                    date_delivrance_caci = datetime.strptime(date_str, '%d/%m/%Y').date()
                                except ValueError:
                                    errors.append(f"Ligne {index + 2}: date fin validité CACI '{date_str}' invalide (format DD/MM/YYYY attendu)")
                                    error_count += 1
                                    continue
                            else:
                                errors.append(f"Ligne {index + 2}: date fin validité CACI '{date_str}' format incorrect (DD/MM/YYYY attendu)")
                                error_count += 1
                                continue
                        else:
                            date_delivrance_caci = datetime.now().date()
                        
                        # Validation du niveau
                        niveau = str(row['niveau']).strip() if pd.notna(row['niveau']) else 'debutant'
                        if niveau not in niveaux_valides:
                            errors.append(f"Ligne {index + 2}: niveau '{niveau}' invalide (valeurs: {', '.join(niveaux_valides)})")
                            error_count += 1
                            continue
                        
                        # Validation du statut
                        statut = str(row['statut']).strip() if pd.notna(row['statut']) else 'eleve'
                        if statut not in statuts_valides:
                            errors.append(f"Ligne {index + 2}: statut '{statut}' invalide (valeurs: {', '.join(statuts_valides)})")
                            error_count += 1
                            continue
                        
                        # Validation de l'assurance
                        if assurance not in assurances_valides:
                            errors.append(f"Ligne {index + 2}: assurance '{assurance}' invalide (valeurs: {', '.join(assurances_valides)})")
                            error_count += 1
                            continue
                        
                        # Validation des sections
                        sections_invalides = []
                        if 'sections' in df.columns and pd.notna(row['sections']):
                            sections_str = str(row['sections']).strip()
                            if sections_str:
                                section_names = [s.strip() for s in sections_str.split(',')]
                                for section_name in section_names:
                                    if not Section.objects.filter(nom=section_name).exists():
                                        sections_invalides.append(section_name)
                        
                        if sections_invalides:
                            errors.append(f"Ligne {index + 2}: sections inexistantes: {', '.join(sections_invalides)}")
                            error_count += 1
                            continue
                        
                        # Si toutes les validations passent, créer l'adhérent
                        adherent = Adherent.objects.create(
                            nom=nom,
                            prenom=prenom,
                            date_naissance=date_naissance,
                            adresse=str(row['adresse']).strip() if pd.notna(row['adresse']) else '',
                            code_postal=code_postal,
                            ville=ville,
                            email=email,
                            telephone=str(row['telephone']).strip() if pd.notna(row['telephone']) else '',
                            numero_licence=numero_licence,
                            assurance=assurance,
                            date_delivrance_caci=date_delivrance_caci,
                            niveau=niveau,
                            statut=statut,
                        )
                        
                        # Ajouter les sections
                        if 'sections' in df.columns and pd.notna(row['sections']):
                            sections_str = str(row['sections']).strip()
                            if sections_str:
                                section_names = [s.strip() for s in sections_str.split(',')]
                                for section_name in section_names:
                                    try:
                                        section = Section.objects.get(nom=section_name)
                                        adherent.sections.add(section)
                                    except Section.DoesNotExist:
                                        pass
                        
                        success_count += 1
                        imported_adherents.append(f"{nom} {prenom}")
                        
                    except Exception as e:
                        errors.append(f"Ligne {index + 2}: {str(e)}")
                        error_count += 1
                
                # Stocker les résultats dans la session pour l'affichage
                request.session['import_results'] = {
                    'success_count': success_count,
                    'error_count': error_count,
                    'errors': errors,
                    'imported_adherents': imported_adherents
                }
                
                # Messages de résultat
                if success_count > 0:
                    messages.success(request, f'{success_count} adhérent(s) importé(s) avec succès')
                
                if error_count > 0:
                    messages.warning(request, f'{error_count} erreur(s) lors de l\'import')
                
                return render(request, 'gestion/import_adherents_excel.html')
                
            except Exception as e:
                messages.error(request, f'Erreur lors de la lecture du fichier Excel : {str(e)}')
                return render(request, 'gestion/import_adherents_excel.html')
        else:
            messages.error(request, 'Aucun fichier sélectionné')
            return render(request, 'gestion/import_adherents_excel.html')
    
    # Affichage de la page d'import (GET request)
    return render(request, 'gestion/import_adherents_excel.html')

@login_required
def download_excel_template(request):
    """Télécharger le modèle Excel pour l'import d'adhérents"""
    import pandas as pd
    from datetime import date, timedelta
    
    # --- Ajout des champs dans le fichier exemple ---
    data = {
        'nom': ['Dupont', 'Martin', 'Bernard'],
        'prenom': ['Jean', 'Marie', 'Pierre'],
        'date_naissance': ['15/05/1990', '03/12/1985', '22/08/1992'],
        'adresse': ['123 Rue de la Paix, Paris', '456 Avenue des Champs, Lyon', '789 Boulevard de la Mer, Nice'],
        'code_postal': ['75001', '69002', '06000'],
        'ville': ['Paris', 'Lyon', 'Nice'],
        'email': ['jean.dupont@email.com', 'marie.martin@email.com', 'pierre.bernard@email.com'],
        'telephone': ['0123456789', '0987654321', '0567891234'],
        'numero_licence': ['123456', '', '789101'],
        'assurance': ['Piscine', 'Loisir 1', ''],
        'date_delivrance_caci': ['31/12/2025', '30/06/2026', '15/09/2025'],
        'niveau': ['niveau1', 'niveau2', 'debutant'],
        'statut': ['eleve', 'eleve', 'eleve'],
        'sections': ['bapteme,prepa_niveau1', 'prepa_niveau2', 'bapteme']
    }
    
    df = pd.DataFrame(data)
    
    # Créer la réponse HTTP
    from django.http import HttpResponse
    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="modele_import_adherents.xlsx"'
    
    # Écrire le fichier Excel
    with pd.ExcelWriter(response, engine='openpyxl') as writer:
        df.to_excel(writer, sheet_name='Adhérents', index=False)
        
        # Ajouter une feuille avec les instructions
        instructions = pd.DataFrame({
            'Colonne': ['nom', 'prenom', 'date_naissance', 'adresse', 'code_postal', 'ville', 'email', 'telephone', 'numero_licence', 'assurance', 'date_delivrance_caci', 'niveau', 'statut', 'sections'],
            'Description': [
                'Nom de famille (obligatoire)',
                'Prénom (obligatoire)',
                'Date de naissance (format: DD/MM/YYYY)',
                'Adresse complète',
                'Code postal',
                'Ville',
                'Email (obligatoire, unique)',
                'Numéro de téléphone',
                'Numéro de licence (facultatif)',
                "Assurance (valeurs possibles : " + ', '.join([c[0] for c in Adherent.ASSURANCE_CHOICES]) + ")",
                'Date de délivrance du CACI (format: DD/MM/YYYY)',
                "Niveau de plongée (valeurs possibles : " + ', '.join([c[0] for c in Adherent.NIVEAUX_CHOICES]) + ")",
                "Statut (valeurs possibles : " + ', '.join([c[0] for c in Adherent.STATUT_CHOICES]) + ")",
                "Sections (séparées par des virgules : " + ', '.join([c[0] for c in Section.SECTIONS_CHOICES]) + ")"
            ],
            'Obligatoire': ['Oui', 'Oui', 'Non', 'Non', 'Non', 'Non', 'Oui', 'Non', 'Non', 'Non', 'Non', 'Non', 'Non', 'Non'],
            'Exemple': ['Dupont', 'Jean', '15/05/1990', '123 Rue de la Paix, Paris', '75001', 'Paris', 'jean.dupont@email.com', '0123456789', '123456', 'Piscine', '31/12/2025', 'niveau1', 'eleve', 'bapteme,prepa_niveau1']
        })
        
        instructions.to_excel(writer, sheet_name='Instructions', index=False)
    
    return response

# Vues d'authentification personnalisées
from django.contrib.auth.views import LoginView, LogoutView
from django.contrib.auth.decorators import login_required
from django.utils.decorators import method_decorator

class CustomLoginView(LoginView):
    template_name = 'registration/login.html'
    redirect_authenticated_user = True

    def get_success_url(self):
        user = self.request.user
        # Vérifier d'abord si l'utilisateur est Codir
        if user.groups.filter(name='codir').exists():
            return reverse_lazy('dashboard')
        # Vérifier si l'utilisateur est encadrant uniquement (pas Codir)
        elif user.groups.filter(name='encadrant').exists():
            return reverse_lazy('eleve_list')
        # Élève : redirection vers sa fiche adhérent
        elif is_eleve_restreint(user):
            adherent = get_adherent_profile(user)
            if adherent:
                return reverse_lazy('adherent_detail', kwargs={'pk': adherent.pk})
        return super().get_success_url()

class CustomLogoutView(LogoutView):
    next_page = 'login'

# Vues pour les lieux
@method_decorator(group_required('admin'), name='dispatch')
class LieuListView(LoginRequiredMixin, ListView):
    model = Lieu
    template_name = 'gestion/lieu_list.html'
    context_object_name = 'lieux'

@method_decorator(group_required('admin'), name='dispatch')
class LieuCreateView(LoginRequiredMixin, CreateView):
    model = Lieu
    fields = ['nom', 'adresse', 'code_postal', 'ville']
    template_name = 'gestion/lieu_form.html'
    success_url = reverse_lazy('lieu_list')
    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.order_fields(['nom', 'adresse', 'code_postal', 'ville'])
        form.fields['adresse'].required = False
        form.fields['code_postal'].required = False
        form.fields['ville'].required = False
        return form

@method_decorator(group_required('admin'), name='dispatch')
class LieuUpdateView(LoginRequiredMixin, UpdateView):
    model = Lieu
    fields = ['nom', 'adresse', 'code_postal', 'ville']
    template_name = 'gestion/lieu_form.html'
    success_url = reverse_lazy('lieu_list')
    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.order_fields(['nom', 'adresse', 'code_postal', 'ville'])
        form.fields['adresse'].required = False
        form.fields['code_postal'].required = False
        form.fields['ville'].required = False
        return form

@method_decorator(group_required('admin'), name='dispatch')
class LieuDeleteView(LoginRequiredMixin, DeleteView):
    model = Lieu
    template_name = 'gestion/lieu_confirm_delete.html'
    success_url = reverse_lazy('lieu_list')

@login_required
def generer_lien_inscription_seance(request, seance_id):
    seance = get_object_or_404(Seance, pk=seance_id)
    if _is_sortie(seance):
        messages.error(request, "Les liens d'inscription publique ne sont pas disponibles pour les sorties.")
        return redirect(_detail_route_name_for_seance(seance), pk=seance.pk)

    if request.method == 'POST':
        form = GenererLienInscriptionForm(seance, request.POST)
        if form.is_valid():
            LienInscriptionSeance.objects.update_or_create(
                seance=seance,
                defaults={'date_expiration': form.cleaned_data['date_expiration']},
            )
            messages.success(request, "Lien d'inscription généré !")
            return redirect('seance_detail', pk=seance.pk)
    else:
        form = GenererLienInscriptionForm(seance)

    return render(
        request,
        'gestion/generer_lien_inscription_seance.html',
        {
            'form': form,
            'seance': seance,
            'titre_objet': 'Sortie' if _is_sortie(seance) else 'Séance',
            'detail_url_name': _detail_route_name_for_seance(seance),
        },
    )

@login_required
def envoyer_mail_invitation_seance(request, seance_id):
    seance = get_object_or_404(Seance, pk=seance_id)
    lien = seance.liens_inscription.last()
    if not lien:
        messages.error(request, "Aucun lien d'inscription généré pour cette séance.")
        return redirect('seance_detail', pk=seance_id)
    # Récupère tous les destinataires : adhérents du club + non-adhérents actifs
    adherents = Adherent.objects.filter(
        Q(type_personne='adherent') | Q(type_personne='non_adherent', actif=True)
    )
    emails = [a.email for a in adherents if a.email]
    if not emails:
        messages.error(request, "Aucun email d'adhérent trouvé.")
        return redirect('seance_detail', pk=seance_id)
    # Prépare le message
    subject = f"Inscription à la séance du {seance.date.strftime('%d/%m/%Y')} - {seance.lieu.nom}"
    url = request.build_absolute_uri(f"/inscription/{lien.uuid}/")
    message_txt = render_to_string('gestion/email_invitation_seance.txt', {'seance': seance, 'lien': lien, 'url': url})
    message_html = render_to_string('gestion/email_invitation_seance.html', {'seance': seance, 'lien': lien, 'url': url})
    # Pas d'envoi en copie pour les invitations
    datatuple = [(subject, adherent, [adherent.email]) for adherent in adherents if adherent.email]
    from django.core.mail import EmailMultiAlternatives
    # Liste pour stocker les destinataires qui ont reçu le mail
    destinataires_envoyes = []
    for subject, adherent, recipient_list in datatuple:
        url = request.build_absolute_uri(f"/inscription/{lien.uuid}/")
        context = {'seance': seance, 'lien': lien, 'url': url, 'adherent': adherent}
        message_txt = render_to_string('gestion/email_invitation_seance.txt', context)
        message_html = render_to_string('gestion/email_invitation_seance.html', context)
        email = EmailMultiAlternatives(subject, message_txt, None, recipient_list)
        email.attach_alternative(message_html, "text/html")
        # Attacher l'image de signature en inline
        signature_img_path = os.path.join(settings.BASE_DIR, 'static', 'Signature_mouss2.png')
        if os.path.exists(signature_img_path):
            with open(signature_img_path, 'rb') as img:
                mime_img = MIMEImage(img.read(), _subtype='png')
                mime_img.add_header('Content-ID', '<signature_mouss2>')
                mime_img.add_header('Content-Disposition', 'inline', filename='Signature_mouss2.png')
                email.attach(mime_img)
        email.send()
        # Ajouter le destinataire à la liste
        destinataires_envoyes.append({
            'nom': adherent.nom,
            'prenom': adherent.prenom,
            'email': adherent.email
        })
    # Stocker la liste des destinataires dans la session pour l'affichage
    request.session['destinataires_invitation_envoyes'] = destinataires_envoyes
    # Stocker aussi dans la session pour l'export Excel (avec la date de la séance)
    request.session['destinataires_invitation_export'] = {
        'destinataires': destinataires_envoyes,
        'seance_id': seance_id,
        'date_seance': seance.date.strftime('%d/%m/%Y'),
        'lieu': str(seance.lieu.nom) if seance.lieu else ''
    }
    messages.success(request, f"Invitation envoyée à {len(emails)} adhérents.")
    return redirect('seance_detail', pk=seance_id)


@login_required
def exporter_destinataires_evaluation_excel(request, seance_id):
    """Exporte la liste des destinataires des liens d'évaluation en Excel"""
    import openpyxl
    from openpyxl.utils import get_column_letter
    from openpyxl.styles import Alignment, Font, PatternFill
    from django.http import HttpResponse
    
    seance = get_object_or_404(Seance, pk=seance_id)
    detail_route_name = _detail_route_name_for_seance(seance)
    
    # Récupérer les destinataires depuis la session
    if 'destinataires_evaluation_export' not in request.session:
        messages.error(request, "Aucune liste de destinataires disponible pour l'export.")
        return redirect(detail_route_name, pk=seance_id)
    
    export_data = request.session.get('destinataires_evaluation_export', {})
    destinataires = export_data.get('destinataires', [])
    
    if not destinataires:
        messages.error(request, "Aucun destinataire à exporter.")
        return redirect(detail_route_name, pk=seance_id)
    
    # Création du workbook
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Destinataires liens évaluation'
    
    # En-tête avec informations de la séance
    ws.append(['Séance du ' + export_data.get('date_seance', ''), ''])
    ws.append(['Lieu : ' + export_data.get('lieu', ''), ''])
    ws.append([''])  # Ligne vide
    
    # En-têtes du tableau
    headers = ['Nom', 'Prénom', 'Email', 'Palanquée']
    ws.append(headers)
    
    # Style pour les en-têtes
    header_fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    
    for col_num, header in enumerate(headers, 1):
        cell = ws.cell(row=4, column=col_num)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal='center', vertical='center')
    
    # Données
    for dest in destinataires:
        ws.append([
            dest.get('nom', '').upper(),
            dest.get('prenom', '').capitalize(),
            dest.get('email', ''),
            dest.get('palanquee', '')
        ])
    
    # Ajuster la largeur des colonnes
    ws.column_dimensions[get_column_letter(1)].width = 25  # Nom
    ws.column_dimensions[get_column_letter(2)].width = 25  # Prénom
    ws.column_dimensions[get_column_letter(3)].width = 35  # Email
    ws.column_dimensions[get_column_letter(4)].width = 30  # Palanquée
    
    # Réponse HTTP
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    date_str = export_data.get('date_seance', '').replace('/', '-')
    filename = f"destinataires_evaluation_{date_str}.xlsx"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    
    wb.save(response)
    return response


@login_required
def exporter_destinataires_pdf_excel(request, seance_id):
    """Exporte la liste des destinataires des PDF palanquées en Excel"""
    import openpyxl
    from openpyxl.utils import get_column_letter
    from openpyxl.styles import Alignment, Font, PatternFill
    from django.http import HttpResponse

    seance = get_object_or_404(Seance, pk=seance_id)
    detail_route_name = _detail_route_name_for_seance(seance)

    if 'destinataires_pdf_export' not in request.session:
        messages.error(request, "Aucune liste de destinataires disponible pour l'export.")
        return redirect(detail_route_name, pk=seance_id)

    export_data = request.session.get('destinataires_pdf_export', {})
    destinataires = export_data.get('destinataires', [])

    if not destinataires:
        messages.error(request, "Aucun destinataire à exporter.")
        return redirect(detail_route_name, pk=seance_id)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Destinataires PDF palanquées'

    ws.append(['Séance du ' + export_data.get('date_seance', ''), ''])
    ws.append(['Lieu : ' + export_data.get('lieu', ''), ''])
    ws.append([''])

    headers = ['Nom', 'Prénom', 'Email', 'Palanquée']
    ws.append(headers)

    header_fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")

    for col_num, header in enumerate(headers, 1):
        cell = ws.cell(row=4, column=col_num)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal='center', vertical='center')

    for dest in destinataires:
        ws.append([
            dest.get('nom', '').upper(),
            dest.get('prenom', '').capitalize(),
            dest.get('email', ''),
            dest.get('palanquee', '')
        ])

    ws.column_dimensions[get_column_letter(1)].width = 25
    ws.column_dimensions[get_column_letter(2)].width = 25
    ws.column_dimensions[get_column_letter(3)].width = 35
    ws.column_dimensions[get_column_letter(4)].width = 30

    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    date_str = export_data.get('date_seance', '').replace('/', '-')
    filename = f"destinataires_pdf_palanquees_{date_str}.xlsx"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'

    wb.save(response)
    return response


@login_required
def exporter_destinataires_invitation_excel(request, seance_id):
    """Exporte la liste des destinataires de l'invitation en Excel"""
    import openpyxl
    from openpyxl.utils import get_column_letter
    from openpyxl.styles import Alignment, Font, PatternFill
    from django.http import HttpResponse
    
    seance = get_object_or_404(Seance, pk=seance_id)
    
    # Récupérer les destinataires depuis la session
    if 'destinataires_invitation_export' not in request.session:
        messages.error(request, "Aucune liste de destinataires disponible pour l'export.")
        return redirect('seance_detail', pk=seance_id)
    
    export_data = request.session.get('destinataires_invitation_export', {})
    destinataires = export_data.get('destinataires', [])
    
    if not destinataires:
        messages.error(request, "Aucun destinataire à exporter.")
        return redirect('seance_detail', pk=seance_id)
    
    # Création du workbook
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Destinataires invitation'
    
    # En-tête avec informations de la séance
    ws.append(['Séance du ' + export_data.get('date_seance', ''), ''])
    ws.append(['Lieu : ' + export_data.get('lieu', ''), ''])
    ws.append([''])  # Ligne vide
    
    # En-têtes du tableau
    headers = ['Nom', 'Prénom', 'Email']
    ws.append(headers)
    
    # Style pour les en-têtes
    header_fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    
    for col_num, header in enumerate(headers, 1):
        cell = ws.cell(row=4, column=col_num)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal='center', vertical='center')
    
    # Données
    for dest in destinataires:
        ws.append([
            dest.get('nom', '').upper(),
            dest.get('prenom', '').capitalize(),
            dest.get('email', '')
        ])
    
    # Ajuster la largeur des colonnes
    ws.column_dimensions[get_column_letter(1)].width = 25  # Nom
    ws.column_dimensions[get_column_letter(2)].width = 25  # Prénom
    ws.column_dimensions[get_column_letter(3)].width = 35  # Email
    
    # Réponse HTTP
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    date_str = export_data.get('date_seance', '').replace('/', '-')
    filename = f"destinataires_invitation_{date_str}.xlsx"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    
    wb.save(response)
    return response

@login_required
def exporter_destinataires_communication_excel(request, seance_id):
    """Exporte la liste des destinataires de la communication en Excel"""
    import openpyxl
    from openpyxl.utils import get_column_letter
    from openpyxl.styles import Alignment, Font, PatternFill
    from django.http import HttpResponse
    
    seance = get_object_or_404(Seance, pk=seance_id)
    
    # Récupérer les destinataires depuis la session
    if 'destinataires_communication_export' not in request.session:
        messages.error(request, "Aucune liste de destinataires disponible pour l'export.")
        return redirect('seance_communiquer', pk=seance_id)
    
    export_data = request.session.get('destinataires_communication_export', {})
    destinataires = export_data.get('destinataires', [])
    
    if not destinataires:
        messages.error(request, "Aucun destinataire à exporter.")
        return redirect('seance_communiquer', pk=seance_id)
    
    # Création du workbook
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Destinataires communication'
    
    # En-tête avec informations de la séance
    ws.append(['Séance du ' + export_data.get('date_seance', ''), ''])
    ws.append(['Lieu : ' + export_data.get('lieu', ''), ''])
    ws.append(['Objet : ' + export_data.get('objet', ''), ''])
    ws.append([''])  # Ligne vide
    
    # En-têtes du tableau
    headers = ['Nom', 'Prénom', 'Email']
    ws.append(headers)
    
    # Style pour les en-têtes
    header_fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    
    for col_num, header in enumerate(headers, 1):
        cell = ws.cell(row=5, column=col_num)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal='center', vertical='center')
    
    # Données
    for dest in destinataires:
        ws.append([
            dest.get('nom', '').upper(),
            dest.get('prenom', '').capitalize(),
            dest.get('email', '')
        ])
    
    # Ajuster la largeur des colonnes
    ws.column_dimensions[get_column_letter(1)].width = 25  # Nom
    ws.column_dimensions[get_column_letter(2)].width = 25  # Prénom
    ws.column_dimensions[get_column_letter(3)].width = 35  # Email
    
    # Réponse HTTP
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    date_str = export_data.get('date_seance', '').replace('/', '-')
    filename = f"destinataires_communication_{date_str}.xlsx"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    
    wb.save(response)
    return response

@login_required
def exporter_destinataires_adherents_excel(request):
    """Exporte la liste des destinataires de la communication avec les adhérents en Excel"""
    if not peut_consulter_adherents(request.user):
        return redirect('login')
    import openpyxl
    from openpyxl.utils import get_column_letter
    from openpyxl.styles import Alignment, Font, PatternFill
    from django.http import HttpResponse
    
    # Récupérer les destinataires depuis la session
    if 'destinataires_adherents_export' not in request.session:
        messages.error(request, "Aucune liste de destinataires disponible pour l'export.")
        return redirect('adherents_communiquer')
    
    export_data = request.session.get('destinataires_adherents_export', {})
    destinataires = export_data.get('destinataires', [])
    
    if not destinataires:
        messages.error(request, "Aucun destinataire à exporter.")
        return redirect('adherents_communiquer')
    
    # Création du workbook
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Destinataires communication'
    
    # En-tête avec informations
    ws.append(['Objet : ' + export_data.get('objet', ''), ''])
    ws.append([''])  # Ligne vide
    
    # En-têtes du tableau
    headers = ['Nom', 'Prénom', 'Email']
    ws.append(headers)
    
    # Style pour les en-têtes
    header_fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    
    for col_num, header in enumerate(headers, 1):
        cell = ws.cell(row=3, column=col_num)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal='center', vertical='center')
    
    # Données
    for dest in destinataires:
        ws.append([
            dest.get('nom', '').upper(),
            dest.get('prenom', '').capitalize(),
            dest.get('email', '')
        ])
    
    # Ajuster la largeur des colonnes
    ws.column_dimensions[get_column_letter(1)].width = 25  # Nom
    ws.column_dimensions[get_column_letter(2)].width = 25  # Prénom
    ws.column_dimensions[get_column_letter(3)].width = 35  # Email
    
    # Réponse HTTP
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    from datetime import datetime
    date_str = datetime.now().strftime('%Y-%m-%d')
    filename = f"destinataires_adherents_{date_str}.xlsx"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    
    wb.save(response)
    return response

@login_required
def exporter_destinataires_covoiturage_excel(request, seance_id):
    """Exporte la liste des destinataires du mail de covoiturage en Excel"""
    import openpyxl
    from openpyxl.utils import get_column_letter
    from openpyxl.styles import Alignment, Font, PatternFill
    from django.http import HttpResponse
    
    seance = get_object_or_404(Seance, pk=seance_id)
    
    # Récupérer les destinataires depuis la session
    if 'destinataires_covoiturage_export' not in request.session:
        messages.error(request, "Aucune liste de destinataires disponible pour l'export.")
        return redirect('seance_detail', pk=seance_id)
    
    export_data = request.session.get('destinataires_covoiturage_export', {})
    destinataires = export_data.get('destinataires', [])
    
    if not destinataires:
        messages.error(request, "Aucun destinataire à exporter.")
        return redirect('seance_detail', pk=seance_id)
    
    # Création du workbook
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Destinataires covoiturage'
    
    # En-tête avec informations de la séance
    ws.append(['Séance du ' + export_data.get('date_seance', ''), ''])
    ws.append(['Lieu : ' + export_data.get('lieu', ''), ''])
    ws.append([''])  # Ligne vide
    
    # En-têtes du tableau
    headers = ['Nom', 'Prénom', 'Email', 'Rôle']
    ws.append(headers)
    
    # Style pour les en-têtes
    header_fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    
    for col_num, header in enumerate(headers, 1):
        cell = ws.cell(row=4, column=col_num)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal='center', vertical='center')
    
    # Données
    for dest in destinataires:
        ws.append([
            dest.get('nom', '').upper(),
            dest.get('prenom', '').capitalize(),
            dest.get('email', ''),
            dest.get('role', '')
        ])
    
    # Ajuster la largeur des colonnes
    ws.column_dimensions[get_column_letter(1)].width = 25  # Nom
    ws.column_dimensions[get_column_letter(2)].width = 25  # Prénom
    ws.column_dimensions[get_column_letter(3)].width = 35  # Email
    ws.column_dimensions[get_column_letter(4)].width = 15  # Rôle
    
    # Réponse HTTP
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    date_str = export_data.get('date_seance', '').replace('/', '-')
    filename = f"destinataires_covoiturage_{date_str}.xlsx"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    
    wb.save(response)
    return response

def inscription_seance_uuid(request, uuid):
    lien = get_object_or_404(LienInscriptionSeance, uuid=uuid)
    now = timezone.now()
    if now > lien.date_expiration:
        return render(request, 'gestion/inscription_expiree.html', {'seance': lien.seance})
    seance = lien.seance
    return render(request, 'gestion/inscription_seance.html', {
        'seance': seance,
        'lien': lien,
        'inscriptions_completes': seance.inscriptions.count() >= MAX_INSCRITS_SEANCE_LIEN,
        'max_inscrits': MAX_INSCRITS_SEANCE_LIEN,
    })


def _envoyer_mail_inscription_seance(request, seance, personne, lien, liste_attente=False):
    if not personne.email:
        return
    from django.core.mail import EmailMessage
    if liste_attente:
        subject = f"Liste d'attente — séance du {seance.date.strftime('%d/%m/%Y')}"
        template = 'gestion/email_confirmation_liste_attente.txt'
        context = {'seance': seance, 'personne': personne}
    else:
        subject = f"Confirmation d'inscription à la séance du {seance.date.strftime('%d/%m/%Y')}"
        template = 'gestion/email_confirmation_inscription.txt'
        url = request.build_absolute_uri(f"/inscription/{lien.uuid}/")
        context = {'seance': seance, 'personne': personne, 'url': url}
    message = render_to_string(template, context)
    email = EmailMessage(subject, message, None, [personne.email])
    email.send(fail_silently=True)


def _inscrire_ou_liste_attente_lien(seance, personne, covoiturage='', lieu_covoiturage='', liste_attente=False):
    """
    Crée une inscription via le lien public, ou propose / enregistre une liste d'attente
    si le plafond est atteint. Retourne un dict compatible JsonResponse.
    """
    with transaction.atomic():
        # Verrouille la séance (order_by() vide pour éviter le LEFT JOIN
        # induit par Meta.ordering=['-date','lieu'], incompatible avec FOR UPDATE).
        Seance.objects.select_for_update(of=('self',)).filter(pk=seance.pk).order_by().get()

        inscription = InscriptionSeance.objects.filter(seance=seance, personne=personne).first()
        if inscription:
            inscription.covoiturage = covoiturage or ''
            inscription.lieu_covoiturage = lieu_covoiturage or ''
            inscription.save(update_fields=['covoiturage', 'lieu_covoiturage'])
            return {
                'success': True,
                'message': 'Inscription mise à jour.',
                'liste_attente': False,
                'envoyer_mail': False,
            }

        nb_inscrits = InscriptionSeance.objects.filter(seance=seance).count()
        attente = ListeAttenteSeance.objects.filter(seance=seance, personne=personne).first()

        # Place disponible : inscription normale (retire aussi d'une éventuelle liste d'attente)
        if nb_inscrits < MAX_INSCRITS_SEANCE_LIEN:
            InscriptionSeance.objects.create(
                seance=seance,
                personne=personne,
                covoiturage=covoiturage or '',
                lieu_covoiturage=lieu_covoiturage or '',
            )
            ListeAttenteSeance.objects.filter(seance=seance, personne=personne).delete()
            return {
                'success': True,
                'liste_attente': False,
                'envoyer_mail': True,
                'message': 'Inscription réussie ! Un email de confirmation vous a été envoyé.',
            }

        # Complet
        if not liste_attente:
            if attente:
                return {
                    'success': False,
                    'message': "Vous êtes déjà inscrit(e) sur la liste d'attente de cette séance.",
                    'deja_liste_attente': True,
                }
            return {
                'success': False,
                'liste_attente_proposee': True,
                'message': MESSAGE_LISTE_ATTENTE_PROPOSEE,
            }

        created_attente = False
        if attente:
            attente.covoiturage = covoiturage or ''
            attente.lieu_covoiturage = lieu_covoiturage or ''
            attente.save(update_fields=['covoiturage', 'lieu_covoiturage'])
        else:
            ListeAttenteSeance.objects.create(
                seance=seance,
                personne=personne,
                covoiturage=covoiturage or '',
                lieu_covoiturage=lieu_covoiturage or '',
            )
            created_attente = True
        return {
            'success': True,
            'liste_attente': True,
            'envoyer_mail': created_attente,
            'message': (
                "Vous avez été inscrit(e) sur la liste d'attente. "
                "Vous serez contacté(e) en cas de désistement."
            ),
        }


@csrf_exempt
@require_POST
def api_inscrire_membre_app(request):
    import json
    try:
        data = json.loads(request.body)
        uuid = data.get('uuid')
        membre_id = data.get('membre_id')
        liste_attente = bool(data.get('liste_attente'))
        lien = LienInscriptionSeance.objects.get(uuid=uuid)
        seance = lien.seance
        membre = Adherent.objects.get(id=membre_id, type_personne='adherent')
        result = _inscrire_ou_liste_attente_lien(
            seance,
            membre,
            covoiturage=data.get('covoiturage', ''),
            lieu_covoiturage=data.get('lieu_covoiturage', ''),
            liste_attente=liste_attente,
        )
        if result.get('success') and result.get('envoyer_mail'):
            _envoyer_mail_inscription_seance(
                request, seance, membre, lien, liste_attente=result.get('liste_attente', False)
            )
            if result.get('liste_attente'):
                result['message'] = (
                    "Vous avez été inscrit(e) sur la liste d'attente. "
                    "Un email de confirmation vous a été envoyé."
                )
        return JsonResponse(result)
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)})

@csrf_exempt
@require_POST
def api_inscrire_non_membre(request):
    uuid = request.POST.get('uuid')
    lien = get_object_or_404(LienInscriptionSeance, uuid=uuid)
    seance = lien.seance
    nom = request.POST.get('nom', '').strip()
    prenom = request.POST.get('prenom', '').strip()
    liste_attente = request.POST.get('liste_attente', '').lower() in ('1', 'true', 'oui', 'yes')
    non_membre = Adherent.objects.filter(type_personne='non_adherent', nom__iexact=nom, prenom__iexact=prenom).first()
    from .forms import PublicNonAdherentInscriptionForm
    debug_msgs = []
    debug_msgs.append(f"POST: {dict(request.POST)}")
    if non_membre and InscriptionSeance.objects.filter(seance=seance, personne=non_membre).exists():
        debug_msgs.append("Déjà inscrit")
        return JsonResponse({'success': False, 'message': 'Vous êtes déjà inscrit à cette séance.', 'debug': debug_msgs})
    if non_membre:
        form = PublicNonAdherentInscriptionForm(request.POST, request.FILES, instance=non_membre)
        debug_msgs.append("Form instance existant (AdherentPublicForm)")
    else:
        form = PublicNonAdherentInscriptionForm(request.POST, request.FILES)
        debug_msgs.append("Form nouvelle instance (AdherentPublicForm)")
    if form.is_valid():
        personne = form.save(commit=False)
        personne.type_personne = 'non_adherent'
        personne.save()
        form.save_m2m()
        debug_msgs.append(f"Formulaire valide, personne id={personne.id}")
        covoiturage = form.cleaned_data.get('covoiturage', '')
        lieu_covoiturage = form.cleaned_data.get('lieu_covoiturage', '')
        result = _inscrire_ou_liste_attente_lien(
            seance,
            personne,
            covoiturage=covoiturage,
            lieu_covoiturage=lieu_covoiturage,
            liste_attente=liste_attente,
        )
        result['debug'] = debug_msgs
        if result.get('success') and result.get('envoyer_mail'):
            try:
                _envoyer_mail_inscription_seance(
                    request, seance, personne, lien, liste_attente=result.get('liste_attente', False)
                )
                debug_msgs.append("Mail envoyé")
                if result.get('liste_attente'):
                    result['message'] = (
                        "Vous avez été inscrit(e) sur la liste d'attente. "
                        "Un email de confirmation vous a été envoyé."
                    )
            except Exception as mail_e:
                debug_msgs.append(f"Erreur envoi mail: {str(mail_e)}")
                print(f"[INSCRIPTION] Erreur envoi mail: {str(mail_e)}")
        return JsonResponse(result)
    else:
        debug_msgs.append(f"Form errors: {form.errors}")
        return JsonResponse({'success': False, 'message': 'Erreur : ' + str(form.errors), 'debug': debug_msgs})

@login_required
def supprimer_inscription_seance(request, inscription_id):
    inscription = get_object_or_404(InscriptionSeance, id=inscription_id)
    seance = inscription.seance
    seance_id = seance.id
    if request.method == 'POST':
        inscription.delete()
        messages.success(request, "Inscription supprimée avec succès.")
        return redirect(_detail_route_name_for_seance(seance), pk=seance_id)
    return render(request, 'gestion/inscription_confirm_delete.html', {'inscription': inscription})


@login_required
@require_POST
def supprimer_liste_attente_seance(request, attente_id):
    attente = get_object_or_404(ListeAttenteSeance, id=attente_id)
    seance = attente.seance
    attente.delete()
    messages.success(request, "Personne retirée de la liste d'attente.")
    return redirect(_detail_route_name_for_seance(seance), pk=seance.id)


@login_required
def exporter_inscrits_seance(request, seance_id):
    import openpyxl
    from openpyxl.utils import get_column_letter
    from openpyxl.styles import Alignment
    seance = get_object_or_404(Seance, pk=seance_id)
    inscrits = seance.inscriptions.select_related('personne').all()
    # Sépare encadrants et autres
    encadrants = [i.personne for i in inscrits if i.personne.statut == 'encadrant']
    eleves = [i.personne for i in inscrits if i.personne.statut != 'encadrant']
    # Création du workbook
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Inscrits séance'
    # Ligne 1 : Date
    ws.append([f"Date : {seance.date.strftime('%d/%m/%Y')}"])
    # Ligne 2 : Encadrants
    row2 = [None, None, None, 'Encadrant']
    for enc in encadrants:
        row2.append(f"{enc.nom} {enc.prenom}")
    ws.append(row2)
    # Ligne 3 : En-têtes
    headers = ['Nom Prénom', 'Niveau', 'Section', 'Profondeur max']
    headers += ['' for _ in encadrants]
    ws.append(headers)
    # Lignes suivantes : inscrits
    for eleve in eleves:
        nom_prenom = f"{eleve.nom} {eleve.prenom}"
        niveau = eleve.get_niveau_display() if hasattr(eleve, 'get_niveau_display') else ''
        sections = ', '.join([s.get_nom_display() for s in eleve.sections.all()])
        row = [nom_prenom, niveau, sections, '']
        row += ['' for _ in encadrants]
        ws.append(row)
    # Mise en forme : texte vertical pour les encadrants
    for idx, enc in enumerate(encadrants, start=5):
        cell = ws.cell(row=2, column=idx)
        cell.alignment = Alignment(text_rotation=90, vertical='bottom', horizontal='center')
    # Largeur des colonnes
    for i, col in enumerate(ws.columns, 1):
        ws.column_dimensions[get_column_letter(i)].width = 18
    # Export
    from django.http import HttpResponse
    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = f'attachment; filename="inscrits_seance_{seance.id}.xlsx"'
    wb.save(response)
    return response

@login_required
def exporter_covoiturage_seance(request, seance_id):
    import pandas as pd
    seance = get_object_or_404(Seance, pk=seance_id)
    inscrits = seance.inscriptions.select_related('personne').all()
    data = []
    for ins in inscrits:
        data.append({
            'Nom': ins.personne.nom,
            'Prénom': ins.personne.prenom,
            'Type': 'Adhérent' if ins.personne.type_personne == 'adherent' else 'Non adhérent',
            'Covoiturage': dict(ins.COVOITURAGE_CHOICES).get(ins.covoiturage, ''),
            'Lieu de prise en charge': ins.lieu_covoiturage or '',
        })
    df = pd.DataFrame(data)
    from django.http import HttpResponse
    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = f'attachment; filename="covoiturage_seance_{seance.id}.xlsx"'
    with pd.ExcelWriter(response, engine='openpyxl') as writer:
        df.to_excel(writer, index=False)
    return response

@method_decorator(csrf_protect, name='dispatch')
class AdherentPublicCreateView(CreateView):
    model = Adherent
    form_class = AdherentPublicForm
    template_name = 'gestion/adherent_public_form.html'
    success_url = None  # Pas de redirection

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['inscription_2025_2026'] = getattr(self, 'inscription_2025_2026', False)
        return context

    def dispatch(self, request, *args, **kwargs):
        self.inscription_2025_2026 = kwargs.get('inscription_2025_2026', False)
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        form.save()
        return self.render_to_response(self.get_context_data(form=self.form_class(), inscription_success=True))

    def form_invalid(self, form):
        return self.render_to_response(self.get_context_data(form=form, inscription_success=False))

@method_decorator(group_required('admin'), name='dispatch')
class ExerciceListView(LoginRequiredMixin, ListView):
    model = Exercice
    template_name = 'gestion/exercice_list.html'
    context_object_name = 'exercices'

    def get_queryset(self):
        return Exercice.objects.filter(type=Exercice.TYPE_CLASSIQUE)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['is_evaluation'] = False
        context['titre_page'] = 'Exercices'
        context['create_url_name'] = 'exercice_create'
        context['update_url_name'] = 'exercice_update'
        context['delete_url_name'] = 'exercice_delete'
        return context

@method_decorator(group_required('admin'), name='dispatch')
class ExerciceCreateView(LoginRequiredMixin, CreateView):
    model = Exercice
    form_class = ExerciceForm
    template_name = 'gestion/exercice_form.html'
    success_url = reverse_lazy('exercice_list')

    def form_valid(self, form):
        form.instance.type = Exercice.TYPE_CLASSIQUE
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['is_evaluation'] = False
        context['list_url_name'] = 'exercice_list'
        return context

@method_decorator(group_required('admin'), name='dispatch')
class ExerciceUpdateView(LoginRequiredMixin, UpdateView):
    model = Exercice
    form_class = ExerciceForm
    template_name = 'gestion/exercice_form.html'
    success_url = reverse_lazy('exercice_list')

    def get_queryset(self):
        return Exercice.objects.filter(type=Exercice.TYPE_CLASSIQUE)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['is_evaluation'] = False
        context['list_url_name'] = 'exercice_list'
        return context

@method_decorator(group_required('admin'), name='dispatch')
class ExerciceDeleteView(LoginRequiredMixin, DeleteView):
    model = Exercice
    template_name = 'gestion/exercice_confirm_delete.html'
    success_url = reverse_lazy('exercice_list')

    def get_queryset(self):
        return Exercice.objects.filter(type=Exercice.TYPE_CLASSIQUE)


@method_decorator(group_required('admin'), name='dispatch')
class ExerciceEvaluationListView(ExerciceListView):
    def get_queryset(self):
        return Exercice.objects.filter(type=Exercice.TYPE_EVALUATION)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['is_evaluation'] = True
        context['titre_page'] = "Exercices d'évaluation"
        context['create_url_name'] = 'exercice_evaluation_create'
        context['update_url_name'] = 'exercice_evaluation_update'
        context['delete_url_name'] = 'exercice_evaluation_delete'
        return context


@method_decorator(group_required('admin'), name='dispatch')
class ExerciceEvaluationCreateView(ExerciceCreateView):
    form_class = ExerciceEvaluationForm
    success_url = reverse_lazy('exercice_evaluation_list')

    def form_valid(self, form):
        form.instance.type = Exercice.TYPE_EVALUATION
        return CreateView.form_valid(self, form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['is_evaluation'] = True
        context['list_url_name'] = 'exercice_evaluation_list'
        return context


@method_decorator(group_required('admin'), name='dispatch')
class ExerciceEvaluationUpdateView(ExerciceUpdateView):
    form_class = ExerciceEvaluationForm
    success_url = reverse_lazy('exercice_evaluation_list')

    def get_queryset(self):
        return Exercice.objects.filter(type=Exercice.TYPE_EVALUATION)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['is_evaluation'] = True
        context['list_url_name'] = 'exercice_evaluation_list'
        return context


@method_decorator(group_required('admin'), name='dispatch')
class ExerciceEvaluationDeleteView(ExerciceDeleteView):
    success_url = reverse_lazy('exercice_evaluation_list')

    def get_queryset(self):
        return Exercice.objects.filter(type=Exercice.TYPE_EVALUATION)


def _cell_str(value):
    if value is None:
        return ''
    return str(value).strip()


def _import_exercices_evaluation_from_workbook(wb):
    """
    Importe les exercices d'évaluation depuis un classeur type Programme.xlsx.
    Colonne B : préfixe compétence (nom commence par cette valeur)
    Colonne C + D : nom de l'exercice ({C}_{D})
    Colonne E : description
    """
    created = 0
    created_without_link = 0
    skipped_exists = 0
    linked_only = 0
    errors = []
    warnings = []
    current_competence_code = None

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        for row_idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
            cells = list(row) if row else []
            while len(cells) < 5:
                cells.append(None)
            col_b, col_c, col_d, col_e = (
                _cell_str(cells[1]),
                _cell_str(cells[2]),
                _cell_str(cells[3]),
                _cell_str(cells[4]),
            )
            if col_b:
                current_competence_code = col_b
            if not col_c or not col_d:
                continue
            nom = f"{col_c}_{col_d}"
            if len(nom) > 200:
                errors.append(
                    f"Feuille {sheet_name}, ligne {row_idx} : nom trop long ({len(nom)} caractères, max 200)."
                )
                continue
            description = col_e

            competence = None
            if not current_competence_code:
                warnings.append(
                    f"Feuille {sheet_name}, ligne {row_idx} : « {nom} » importé sans lien (aucune compétence en col. B)."
                )
            else:
                competences = Competence.objects.filter(nom__startswith=current_competence_code)
                competence_count = competences.count()
                if competence_count == 0:
                    warnings.append(
                        f"Feuille {sheet_name}, ligne {row_idx} : « {nom} » importé sans lien "
                        f"(compétence « {current_competence_code} » introuvable)."
                    )
                else:
                    if competence_count > 1:
                        warnings.append(
                            f"Feuille {sheet_name}, ligne {row_idx} : plusieurs compétences pour "
                            f"« {current_competence_code} », la première est utilisée."
                        )
                    competence = competences.first()

            exercice = Exercice.objects.filter(nom=nom, type=Exercice.TYPE_EVALUATION).first()
            if exercice:
                skipped_exists += 1
                if competence and not competence.exercices.filter(pk=exercice.pk).exists():
                    competence.exercices.add(exercice)
                    linked_only += 1
                continue

            exercice = Exercice.objects.create(
                nom=nom,
                description=description,
                type=Exercice.TYPE_EVALUATION,
            )
            if competence:
                competence.exercices.add(exercice)
                created += 1
            else:
                created_without_link += 1

    return {
        'created': created,
        'created_without_link': created_without_link,
        'skipped_exists': skipped_exists,
        'linked_only': linked_only,
        'errors': errors,
        'warnings': warnings,
    }


@login_required
@group_required('admin')
def import_exercices_evaluation_excel(request):
    """Import des exercices d'évaluation depuis Programme.xlsx (colonnes B, C, D, E)."""
    programme_path = os.path.join(settings.BASE_DIR, 'Programme.xlsx')
    default_available = os.path.isfile(programme_path)

    if request.method == 'POST':
        use_default = request.POST.get('use_default') == '1'
        try:
            if use_default:
                if not default_available:
                    messages.error(request, "Le fichier Programme.xlsx est introuvable à la racine du projet.")
                    return redirect('import_exercices_evaluation_excel')
                wb = openpyxl.load_workbook(programme_path, read_only=True, data_only=True)
            else:
                excel_file = request.FILES.get('excel_file')
                if not excel_file:
                    messages.error(request, "Veuillez sélectionner un fichier Excel.")
                    return redirect('import_exercices_evaluation_excel')
                if not excel_file.name.endswith(('.xlsx', '.xls')):
                    messages.error(request, "Veuillez sélectionner un fichier Excel (.xlsx ou .xls).")
                    return redirect('import_exercices_evaluation_excel')
                wb = openpyxl.load_workbook(excel_file, read_only=True, data_only=True)

            stats = _import_exercices_evaluation_from_workbook(wb)
            wb.close()

            if stats['created']:
                messages.success(
                    request,
                    f"{stats['created']} exercice(s) d'évaluation créé(s) et lié(s) aux compétences.",
                )
            if stats['created_without_link']:
                messages.success(
                    request,
                    f"{stats['created_without_link']} exercice(s) créé(s) sans lien compétence "
                    f"(compétence absente ou introuvable).",
                )
            if stats['skipped_exists']:
                messages.info(
                    request,
                    f"{stats['skipped_exists']} exercice(s) déjà existant(s) (non recréés).",
                )
            if stats['linked_only']:
                messages.info(
                    request,
                    f"{stats['linked_only']} exercice(s) existant(s) relié(s) à une compétence.",
                )
            for err in stats['errors'][:20]:
                messages.error(request, err)
            if len(stats['errors']) > 20:
                messages.error(
                    request,
                    f"... et {len(stats['errors']) - 20} autre(s) erreur(s).",
                )
            for warn in stats['warnings'][:20]:
                messages.warning(request, warn)
            if len(stats['warnings']) > 20:
                messages.warning(
                    request,
                    f"... et {len(stats['warnings']) - 20} autre(s) avertissement(s) (sans lien).",
                )
            if (
                not stats['created']
                and not stats['created_without_link']
                and not stats['linked_only']
                and not stats['errors']
            ):
                messages.warning(request, "Aucune ligne d'exercice importable trouvée dans le fichier.")
        except Exception as e:
            messages.error(request, f"Erreur lors de l'import : {e}")
        return redirect('exercice_evaluation_list')

    return render(
        request,
        'gestion/import_exercices_evaluation_excel.html',
        {
            'default_available': default_available,
            'programme_filename': 'Programme.xlsx',
        },
    )


@login_required
def export_adherents_excel(request):
    import pandas as pd
    from django.http import HttpResponse

    if not peut_consulter_adherents(request.user):
        return redirect('login')

    voyage = est_voyage_seul(request.user)
    # Récupération des 3 groupes
    adherents = Adherent.objects.filter(type_personne='adherent').order_by('nom', 'prenom')
    non_adh_actifs = Adherent.objects.none()
    non_adh_inactifs = Adherent.objects.none()
    if not voyage:
        non_adh_actifs = Adherent.objects.filter(type_personne='non_adherent', actif=True).order_by('nom', 'prenom')
        non_adh_inactifs = Adherent.objects.filter(type_personne='non_adherent', actif=False).order_by('nom', 'prenom')

    if voyage:
        colonnes = [
            'Nom', 'Prénom', 'Email', 'Téléphone', 'Adresse', 'Code postal', 'Ville',
            'Assurance', 'Niveau',
        ]
    else:
        colonnes = [
            'Nom', 'Prénom', 'Email', 'Téléphone', 'Adresse', 'Code postal', 'Ville',
            'Numéro de licence', 'Assurance', 'Date délivrance CACI', 'Niveau', 'Statut',
            'Statut licence', 'Section', 'Date de naissance',
        ]

    def adherent_to_dict(a):
        return {
            'Nom': a.nom.upper(),
            'Prénom': a.prenom.capitalize(),
            'Email': a.email,
            'Téléphone': a.telephone,
            'Adresse': a.adresse,
            'Code postal': a.code_postal,
            'Ville': a.ville,
            'Numéro de licence': a.numero_licence,
            'Assurance': a.assurance,
            'Date délivrance CACI': a.date_delivrance_caci,
            'Niveau': a.get_niveau_display() if hasattr(a, 'get_niveau_display') else a.niveau,
            'Statut': a.get_statut_display() if hasattr(a, 'get_statut_display') else a.statut,
            'Statut licence': a.get_statut_licence_display() if hasattr(a, 'get_statut_licence_display') else a.statut_licence,
            'Section': ', '.join([s.get_nom_display() for s in a.sections.all()]),
            'Date de naissance': a.date_naissance,
        }

    # Création des DataFrames
    data_adh = [adherent_to_dict(a) for a in adherents]
    data_non_adh_actifs = [adherent_to_dict(a) for a in non_adh_actifs]
    data_non_adh_inactifs = [adherent_to_dict(a) for a in non_adh_inactifs]

    df_adh = pd.DataFrame(data_adh, columns=colonnes)
    df_non_adh_actifs = pd.DataFrame(data_non_adh_actifs, columns=colonnes)
    df_non_adh_inactifs = pd.DataFrame(data_non_adh_inactifs, columns=colonnes)

    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="adherents.xlsx"'
    with pd.ExcelWriter(response, engine='openpyxl') as writer:
        df_adh.to_excel(writer, sheet_name='Adhérents', index=False)
        if not voyage:
            df_non_adh_actifs.to_excel(writer, sheet_name='Non adhérents actifs', index=False)
            df_non_adh_inactifs.to_excel(writer, sheet_name='Non adhérents désactivés', index=False)
    return response

@login_required
def importer_palanquees_seance(request, seance_id):
    import openpyxl
    seance = get_object_or_404(Seance, pk=seance_id)
    if request.method == 'POST' and request.FILES.get('fichier_palanquees'):
        fichier = request.FILES['fichier_palanquees']
        try:
            wb = openpyxl.load_workbook(fichier)
            ws = wb.active
            # Suppression des palanquées existantes
            seance.palanques.all().delete()
            # Lecture des encadrants (ligne 2, colonnes >= 5)
            encadrants = []
            for col in range(5, ws.max_column+1):
                val = ws.cell(row=2, column=col).value
                if val:
                    nom, *prenom = val.split()
                    prenom = ' '.join(prenom)
                    from gestion.models import Adherent
                    enc = Adherent.objects.filter(nom__iexact=nom.strip(), prenom__iexact=prenom.strip(), statut='encadrant').first()
                    encadrants.append(enc)
                else:
                    encadrants.append(None)
            # Lecture des élèves (lignes >= 4)
            for col_idx, enc in enumerate(encadrants, start=5):
                if not enc:
                    continue
                eleves = []
                profondeurs = []
                for row in range(4, ws.max_row+1):
                    x = ws.cell(row=row, column=col_idx).value
                    if x and str(x).strip().lower() == 'x':
                        nom_prenom = ws.cell(row=row, column=1).value or ''
                        nom, *prenom = nom_prenom.split()
                        prenom = ' '.join(prenom)
                        eleve = Adherent.objects.filter(nom__iexact=nom.strip(), prenom__iexact=prenom.strip()).first()
                        if eleve:
                            eleves.append(eleve)
                            # Profondeur max (colonne 4)
                            prof = ws.cell(row=row, column=4).value
                            try:
                                profondeurs.append(int(prof))
                            except:
                                pass
                if eleves:
                    from gestion.models import Section, Palanquee
                    # Trouver l'élève avec le niveau le plus faible
                    eleve_min = None
                    niveau_min = None
                    for e in eleves:
                        if hasattr(e, 'niveau') and e.niveau:
                            if niveau_min is None or e.niveau < niveau_min:
                                niveau_min = e.niveau
                                eleve_min = e
                    section = eleve_min.sections.first() if eleve_min else None
                    if not section:
                        messages.error(request, f"Aucune section trouvée pour l'élève de niveau le plus faible dans la palanquée de {enc.nom} {enc.prenom}. Palanquée non créée.")
                        continue
                    profondeur_max = min(profondeurs) if profondeurs else None
                    palanquee = Palanquee.objects.create(
                        nom=f"Palanquée {enc.nom} {enc.prenom}",
                        seance=seance,
                        section=section,
                        encadrant=enc,
                        precision_exercices='',
                        profondeur_max=profondeur_max
                    )
                    palanquee.eleves.set(eleves)
            messages.success(request, "Import des palanquées effectué avec succès.")
        except Exception as e:
            messages.error(request, f"Erreur lors de l'import : {str(e)}")
    else:
        messages.error(request, "Aucun fichier fourni.")
    return redirect(_detail_route_name_for_seance(seance), seance_id)

@login_required
def creer_palanquees(request, seance_id):
    seance = get_object_or_404(Seance, pk=seance_id)
    detail_route_name = _detail_route_name_for_seance(seance)
    inscrits = seance.inscriptions.select_related('personne').all()
    # Élèves : ceux qui ont le statut 'eleve' OU les encadrants passés en élève pour cette séance
    eleves = [i.personne for i in inscrits if i.personne.statut == 'eleve' or (i.personne.statut == 'encadrant' and i.role_pour_seance == 'eleve')]
    # Encadrants : ceux qui ont le statut 'encadrant' ET qui ne sont pas passés en élève pour cette séance
    encadrants = [i.personne for i in inscrits if i.personne.statut == 'encadrant' and i.role_pour_seance != 'eleve']
    existing_palanquees = seance.palanques.order_by('id').select_related('encadrant').prefetch_related('eleves', 'palanqueeeleve_set__eleve')
    encadrant_settings = {
        moniteur.id: {'profondeur_max': None, 'duree_max': 40, 'palanquee_id': None}
        for moniteur in encadrants
    }
    existing_affectations = {}
    autonomes_data = []
    existing_aptitudes = {}
    autonome_counter = 0
    existing_mon_palanquees = {}
    existing_autonome_map = {}
    for palanquee in existing_palanquees:
        for palanquee_eleve in palanquee.palanqueeeleve_set.all():
            if palanquee_eleve.aptitude:
                existing_aptitudes[palanquee_eleve.eleve_id] = palanquee_eleve.aptitude
        if palanquee.encadrant_id:
            existing_mon_palanquees[palanquee.encadrant_id] = palanquee
            settings = encadrant_settings.get(palanquee.encadrant_id)
            if settings is None:
                settings = {'profondeur_max': None, 'duree_max': 40, 'palanquee_id': None}
                encadrant_settings[palanquee.encadrant_id] = settings
            settings['profondeur_max'] = palanquee.profondeur_max
            settings['duree_max'] = palanquee.duree if palanquee.duree is not None else 40
            settings['palanquee_id'] = palanquee.id
            for eleve in palanquee.eleves.all():
                existing_affectations.setdefault(eleve.id, set()).add(palanquee.encadrant_id)
        else:
            autonome_counter += 1
            existing_autonome_map[autonome_counter] = palanquee
            autonomes_data.append({
                'num': autonome_counter,
                'eleves': [eleve.id for eleve in palanquee.eleves.all()],
                'profondeur_max': palanquee.profondeur_max,
                'duree_max': palanquee.duree,
                'palanquee_id': palanquee.id
            })
    existing_affectations = {k: list(v) for k, v in existing_affectations.items()}
    autonome_count = len(autonomes_data)

    if request.method == 'POST':
        from django.db import transaction
        affectations = {str(e.id): None for e in eleves}
        palanquees_data = {}
        # Récupérer affectations et champs aptitude
        for eleve in eleves:
            for moniteur in encadrants:
                if request.POST.get(f'affectation_{eleve.id}_{moniteur.id}'):
                    affectations[str(eleve.id)] = moniteur.id
            # aptitude
            palanquees_data[str(eleve.id)] = {
                'aptitude': request.POST.get(f'aptitude_{eleve.id}', '').strip()
            }
        # Récupérer profondeur/durée max par moniteur
        profs = {}
        durees = {}
        for moniteur in encadrants:
            prof = request.POST.get(f'profondeur_max_{moniteur.id}')
            duree = request.POST.get(f'duree_max_{moniteur.id}')
            profs[moniteur.id] = int(prof) if prof else None
            durees[moniteur.id] = int(duree) if duree else None
        # --- Gestion des palanquées autonomes ---
        # Cherche les colonnes autonomes dynamiques
        autonome_cols = []
        for key in request.POST.keys():
            if key.startswith('affectation_autonome_'):
                parts = key.split('_')
                if len(parts) == 4:
                    autonome_num = parts[2]
                    if autonome_num not in autonome_cols:
                        autonome_cols.append(autonome_num)
        # Regroupe les élèves par colonne autonome
        autonomes_groupes = {num: [] for num in autonome_cols}
        for num in autonome_cols:
            for eleve in eleves:
                if request.POST.get(f'affectation_autonome_{num}_{eleve.id}'):
                    autonomes_groupes[num].append(str(eleve.id))
        # --- Fin gestion autonomes ---
        # Vérification : tous les moniteurs doivent avoir au moins un élève
        moniteurs_utilises = set([mid for mid in affectations.values() if mid])
        moniteurs_sans = [m for m in encadrants if m.id not in moniteurs_utilises]
        # Suppression du blocage : on autorise la création même si certains moniteurs n'ont pas d'élève et qu'il n'y a pas de colonne autonome
        # if moniteurs_sans and not autonome_cols:
        #     from django.contrib import messages
        #     messages.error(request, "Tous les moniteurs doivent avoir au moins une palanquée (un élève affecté), ou il doit y avoir au moins une palanquée d'autonomes.")
        #     return render(request, 'gestion/creer_palanquees.html', {
        #         'seance': seance, 'eleves': eleves, 'encadrants': encadrants
        #     })
        # Vérification : élèves non affectés
        eleves_non_aff = [e for e, m in affectations.items() if not m]
        # Retirer les élèves affectés à une palanquée autonome
        for num, eids in autonomes_groupes.items():
            for eid in eids:
                if eid in eleves_non_aff:
                    eleves_non_aff.remove(eid)
        # Suppression de l'avertissement et de la confirmation : on ne bloque plus la création
        # if eleves_non_aff and not request.POST.get('confirm_non_affectes'):
        #     from django.contrib import messages
        #     messages.warning(request, "Certains élèves ne sont pas affectés à une palanquée. Confirmez pour continuer.")
        #     return render(request, 'gestion/creer_palanquees.html', {
        #         'seance': seance, 'eleves': eleves, 'encadrants': encadrants,
        #         'eleves_non_aff': eleves_non_aff, 'demande_confirmation': True
        #     })
        try:
            with transaction.atomic():
                used_palanquee_ids = set()
                deleted_palanquee_ids = set()
                # Regrouper les élèves par moniteur
                groupes = {}
                for eid, mid in affectations.items():
                    if mid:
                        groupes.setdefault(mid, []).append(eid)
                for moniteur in encadrants:
                    eleves_ids = groupes.get(moniteur.id, [])
                    palanquee_obj = existing_mon_palanquees.get(moniteur.id)
                    if eleves_ids:
                        eleves_objs = [e for e in eleves if str(e.id) in eleves_ids]
                        section = None
                        niveau_min = None
                        for e in eleves_objs:
                            s = e.sections.first()
                            if s:
                                if not section or (hasattr(e, 'niveau') and (niveau_min is None or e.niveau < niveau_min)):
                                    section = s
                                    niveau_min = e.niveau
                        if not section:
                            section = moniteur.sections.first()
                        if not section:
                            from .models import Section
                            section = Section.objects.first()
                        if not section:
                            raise ValueError(f"Impossible de créer la palanquée pour {moniteur.nom} {moniteur.prenom} : aucun élève n'a de section et aucune section n'est disponible dans le système.")
                        profondeur_max = profs.get(moniteur.id)
                        duree_max = durees.get(moniteur.id)
                        if palanquee_obj:
                            palanquee_obj.section = section
                            palanquee_obj.encadrant = moniteur
                            palanquee_obj.profondeur_max = profondeur_max
                            palanquee_obj.duree = duree_max
                            palanquee_obj.save()
                            PalanqueeEleve.objects.filter(palanquee=palanquee_obj).delete()
                            palanquee = palanquee_obj
                        else:
                            palanquee = Palanquee.objects.create(
                                nom=f"Palanquée {moniteur.nom} {moniteur.prenom}",
                                seance=seance,
                                section=section,
                                encadrant=moniteur,
                                precision_exercices='',
                                profondeur_max=profondeur_max,
                                duree=duree_max
                            )
                        for eid in eleves_ids:
                            aptitude = palanquees_data[eid]['aptitude']
                            PalanqueeEleve.objects.create(palanquee=palanquee, eleve_id=int(eid), aptitude=aptitude)
                        used_palanquee_ids.add(palanquee.id)
                    else:
                        if palanquee_obj:
                            palanquee_obj.delete()
                            deleted_palanquee_ids.add(palanquee_obj.id)
                # Création des palanquées autonomes
                for num, eids in autonomes_groupes.items():
                    if not eids:
                        num_int = int(num)
                        pal = existing_autonome_map.get(num_int)
                        if pal:
                            pal.delete()
                            deleted_palanquee_ids.add(pal.id)
                        continue
                    eleves_objs = [e for e in eleves if str(e.id) in eids]
                    # Section la plus faible des élèves
                    section = None
                    niveau_min = None
                    for e in eleves_objs:
                        s = e.sections.first()
                        if s:
                            if not section or (hasattr(e, 'niveau') and (niveau_min is None or e.niveau < niveau_min)):
                                section = s
                                niveau_min = e.niveau
                    # Si aucun élève n'a de section, utiliser la première section disponible
                    if not section:
                        from .models import Section
                        section = Section.objects.first()
                    # Si toujours pas de section, lever une erreur
                    if not section:
                        raise ValueError(f"Impossible de créer la palanquée autonome n°{num} : aucun élève n'a de section et aucune section n'est disponible dans le système.")
                    # Récupérer profondeur et durée pour cette colonne autonome
                    prof = request.POST.get(f'profondeur_max_autonome_{num}')
                    duree = request.POST.get(f'duree_max_autonome_{num}')
                    profondeur_max = int(prof) if prof else None
                    duree_max = int(duree) if duree else None
                    num_int = int(num)
                    palanquee_obj = existing_autonome_map.get(num_int)
                    if palanquee_obj:
                        palanquee_obj.section = section
                        palanquee_obj.encadrant = None
                        palanquee_obj.profondeur_max = profondeur_max
                        palanquee_obj.duree = duree_max
                        palanquee_obj.save()
                        PalanqueeEleve.objects.filter(palanquee=palanquee_obj).delete()
                        palanquee = palanquee_obj
                    else:
                        palanquee = Palanquee.objects.create(
                            nom=f"Palanquée autonomes n°{num}",
                            seance=seance,
                            section=section,
                            encadrant=None,
                            precision_exercices='',
                            profondeur_max=profondeur_max,
                            duree=duree_max
                        )
                    for eid in eids:
                        aptitude = palanquees_data[eid]['aptitude']
                        PalanqueeEleve.objects.create(palanquee=palanquee, eleve_id=int(eid), aptitude=aptitude)
                    used_palanquee_ids.add(palanquee.id)
                for pal in existing_palanquees:
                    if pal.id not in used_palanquee_ids and pal.id not in deleted_palanquee_ids:
                        pal.delete()
            from django.contrib import messages
            messages.success(request, "Palanquées créées avec succès.")
            return redirect(detail_route_name, seance_id)
        except Exception as e:
            from django.contrib import messages
            error_message = str(e)
            # Message d'erreur plus explicite pour les problèmes de section
            if 'section' in error_message.lower() or 'NOT NULL constraint failed: gestion_palanquee.section_id' in error_message:
                messages.error(request, f"Erreur lors de la création des palanquées : Un ou plusieurs participants (élèves ou encadrants passés en élève) n'ont pas de section assignée. Veuillez assigner une section à tous les participants avant de créer les palanquées.")
            else:
                messages.error(request, f"Erreur lors de la création des palanquées : {error_message}")
            eleves_sorted = sorted(eleves, key=lambda e: (e.nom.upper(), e.prenom.upper()))
            encadrants_sorted = sorted(encadrants, key=lambda e: (e.nom.upper(), e.prenom.upper()))
            return render(request, 'gestion/creer_palanquees.html', {
                'seance': seance,
                'eleves': eleves_sorted,
                'encadrants': encadrants_sorted,
                'encadrant_settings': encadrant_settings,
                'existing_affectations': existing_affectations,
                'autonomes_data': autonomes_data,
                'existing_aptitudes': existing_aptitudes,
                'autonome_count': autonome_count,
            })
    else:
        eleves = sorted(eleves, key=lambda e: (e.nom.upper(), e.prenom.upper()))
        encadrants = sorted(encadrants, key=lambda e: (e.nom.upper(), e.prenom.upper()))
        return render(request, 'gestion/creer_palanquees.html', {
            'seance': seance,
            'eleves': eleves,
            'encadrants': encadrants,
            'encadrant_settings': encadrant_settings,
            'existing_affectations': existing_affectations,
            'autonomes_data': autonomes_data,
            'existing_aptitudes': existing_aptitudes,
            'autonome_count': autonome_count,
        })

class PalanqueeDeleteView(LoginRequiredMixin, DeleteView):
    model = Palanquee
    template_name = 'gestion/palanquee_confirm_delete.html'
    def get_success_url(self):
        return reverse_lazy(_detail_route_name_for_seance(self.object.seance), kwargs={'pk': self.object.seance.pk})

@login_required
def generer_fiche_securite(request, seance_id):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    from reportlab.lib.units import cm
    from io import BytesIO
    seance = get_object_or_404(Seance, pk=seance_id)
    palanquees = seance.palanques.select_related('encadrant').prefetch_related('eleves')
    buffer = BytesIO()
    p = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    y = height - 2*cm
    p.setFont("Helvetica-Bold", 16)
    p.drawString(2*cm, y, f"FICHE DE SÉCURITÉ CLUB")
    y -= 1*cm
    p.setFont("Helvetica", 12)
    p.drawString(2*cm, y, f"Date : {seance.date.strftime('%d/%m/%Y')}  Heure début : {seance.heure_debut.strftime('%Hh%M') if seance.heure_debut else '-'}  Heure fin : {seance.heure_fin.strftime('%Hh%M') if seance.heure_fin else '-'}")
    y -= 1*cm
    p.drawString(2*cm, y, f"Lieu : {seance.lieu}")
    y -= 1*cm
    if seance.directeur_plongee:
        p.drawString(2*cm, y, f"Directeur de plongée : {seance.directeur_plongee.nom_complet}")
        y -= 1*cm
    p.setFont("Helvetica-Bold", 14)
    p.drawString(2*cm, y, "Palanquées :")
    y -= 0.7*cm
    p.setFont("Helvetica", 12)
    for palanquee in palanquees:
        if y < 5*cm:
            p.showPage()
            y = height - 2*cm
        p.setFont("Helvetica-Bold", 12)
        p.drawString(2*cm, y, f"Palanquée : {palanquee.nom}")
        y -= 0.5*cm
        p.setFont("Helvetica", 12)
        p.drawString(2.5*cm, y, f"Encadrant : {palanquee.encadrant.nom_complet} (Niveau : {palanquee.encadrant.get_niveau_display() if hasattr(palanquee.encadrant, 'get_niveau_display') else ''})")
        y -= 0.5*cm
        eleves = ", ".join([f"{e.nom} {e.prenom} ({e.get_niveau_display() if hasattr(e, 'get_niveau_display') else ''})" for e in palanquee.eleves.all()])
        p.drawString(2.5*cm, y, f"Élèves : {eleves if eleves else '-'}")
        y -= 0.5*cm
        profondeur = palanquee.profondeur_max if palanquee.profondeur_max else '-'
        duree = palanquee.duree if palanquee.duree else '-'
        p.drawString(2.5*cm, y, f"Profondeur max : {profondeur} m   Durée : {duree} min")
        y -= 0.7*cm
        p.line(2*cm, y, width-2*cm, y)
        y -= 0.5*cm
    p.showPage()
    p.save()
    buffer.seek(0)
    return HttpResponse(buffer, content_type='application/pdf')

@login_required
def generer_fiche_securite_excel(request, seance_id):
    import openpyxl
    from pathlib import Path
    from io import BytesIO

    def _niveau_court(adherent):
        mapping = {
            'debutant': 'DEB',
            'niveau1': 'N1',
            'niveau2': 'N2',
            'niveau3': 'N3',
            'niveau4': 'N4',
            'initiateur1': 'E1',
            'initiateur2': 'E2',
            'moniteur_federal1': 'E3',
            'moniteur_federal2': 'E4',
        }
        return mapping.get(getattr(adherent, 'niveau', None), '-')

    def _safe_unmerge_cells(ws, range_string):
        """Dé-fusionne une plage en créant les cellules manquantes (contournement KeyError openpyxl)."""
        from openpyxl.utils import range_boundaries

        min_col, min_row, max_col, max_row = range_boundaries(range_string)
        for row in range(min_row, max_row + 1):
            for col in range(min_col, max_col + 1):
                if (row, col) not in ws._cells:
                    ws.cell(row=row, column=col)
        ws.unmerge_cells(range_string)

    def _restructure_plongee_header(ws):
        """Fusionne PLONGEE n°1/n°2 en « PLONGEE n° » + cellule numéro à côté (BE)."""
        from openpyxl.styles import Alignment

        to_unmerge = []
        for merged_range in list(ws.merged_cells.ranges):
            if merged_range.min_col >= 57 and merged_range.max_row <= 4:
                to_unmerge.append(str(merged_range))
        for ref in to_unmerge:
            _safe_unmerge_cells(ws, ref)
        ws.merge_cells('BE1:BF4')
        ws.merge_cells('BG1:BK4')
        ws['BG1'] = 'PLONGEE n°'
        ws['BE1'] = ''
        for cell_ref in ('BG1', 'BE1'):
            ws[cell_ref].alignment = Alignment(horizontal='center', vertical='center')

    def _set_aptitude_moniteurs_title(ws, row):
        """Titre fusionné B:P sur la ligne des aptitudes moniteurs."""
        from copy import copy
        from openpyxl.styles import Alignment, Border

        col_b, col_p = 2, 16
        to_unmerge = []
        for merged_range in list(ws.merged_cells.ranges):
            if (
                merged_range.min_row == row
                and merged_range.max_row == row
                and merged_range.min_col >= col_b
                and merged_range.max_col <= col_p
            ):
                to_unmerge.append(str(merged_range))
        for ref in to_unmerge:
            _safe_unmerge_cells(ws, ref)
        ws.merge_cells(f'B{row}:P{row}')

        # Même fond que l'en-tête « Nom » (ligne 15), bordures gauche/droite comme la ligne élève suivante.
        header_fill = copy(ws['D15'].fill)
        ref_row_below = row + 1
        left_side = copy(ws.cell(ref_row_below, col_b).border.left)
        right_side = copy(ws.cell(ref_row_below, col_p).border.right)
        for col in range(col_b, col_p + 1):
            cell = ws.cell(row=row, column=col)
            cell.fill = copy(header_fill)
            cell.border = Border(
                left=left_side if col == col_b else None,
                right=right_side if col == col_p else None,
            )

        title_cell = ws[f'B{row}']
        title_cell.value = 'Aptitude moniteurs'
        title_cell.alignment = Alignment(horizontal='center', vertical='center')

    def _apply_row_borders_from_below(ws, row, col_min, col_max):
        """Reproduit les bordures de la ligne suivante (ex. colonnes R → fin palanquées)."""
        from copy import copy
        from openpyxl.styles import Border

        ref_row = row + 1
        for col in range(col_min, col_max + 1):
            ref_border = ws.cell(ref_row, col).border
            ws.cell(row, col).border = Border(
                left=copy(ref_border.left) if ref_border.left else None,
                right=copy(ref_border.right) if ref_border.right else None,
                top=copy(ref_border.top) if ref_border.top else None,
                bottom=copy(ref_border.bottom) if ref_border.bottom else None,
            )

    def _unmerge_cells_on_row(ws, row, col_min, col_max):
        """Dé-fusionne les plages qui chevauchent une ligne et une bande de colonnes."""
        to_unmerge = []
        for merged_range in list(ws.merged_cells.ranges):
            if (
                merged_range.min_row <= row <= merged_range.max_row
                and merged_range.min_col <= col_max
                and merged_range.max_col >= col_min
            ):
                to_unmerge.append(str(merged_range))
        for ref in to_unmerge:
            _safe_unmerge_cells(ws, ref)

    def _row_has_eleve_merges(ws, row):
        for merged_range in ws.merged_cells.ranges:
            if (
                merged_range.min_row == row
                and merged_range.max_row == row
                and merged_range.min_col == 2
                and merged_range.max_col == 3
            ):
                return True
        return False

    def _apply_ligne_eleve_merges(ws, row, col_starts_palanquees):
        """
        Réapplique les fusions d'une ligne élève (B:C, O:P, R:T, palanquées par 3 colonnes).
        Nécessaire pour la dernière ligne après insert_rows, qui perd ses fusions avec openpyxl.
        """
        from openpyxl.utils import column_index_from_string, get_column_letter

        _unmerge_cells_on_row(ws, row, 2, 62)
        for start_col, end_col in (('B', 'C'), ('O', 'P'), ('R', 'T')):
            ws.merge_cells(f'{start_col}{row}:{end_col}{row}')
        for col_start in col_starts_palanquees:
            end_col = get_column_letter(column_index_from_string(col_start) + 2)
            ws.merge_cells(f'{col_start}{row}:{end_col}{row}')

    def _copy_row_styles_from_reference(ws, row, ref_row, col_min, col_max):
        """Copie bordures et fond depuis une ligne de référence (ligne au-dessus)."""
        from copy import copy

        for col in range(col_min, col_max + 1):
            ref_cell = ws.cell(ref_row, col)
            cell = ws.cell(row, col)
            if ref_cell.has_style:
                cell.border = copy(ref_cell.border)
                cell.fill = copy(ref_cell.fill)

    def _generate_sortie_security_sheet(seance):
        """
        Génère la fiche sécurité 'sortie' à partir du modèle ESTARTIT.
        Grille: colonnes = palanquées/moniteurs, lignes = élèves, X = appartenance.
        """
        palanquees = list(
            seance.palanques.select_related('encadrant').prefetch_related('eleves', 'palanqueeeleve_set__eleve')
        )

        # Localiser le modèle (gère l'espace insécable dans le nom de fichier).
        base_dir = Path(settings.BASE_DIR)
        model_candidates = sorted(base_dir.glob('ESTARTIT*securite.xlsx'))
        if not model_candidates:
            model_candidates = sorted(Path('.').glob('ESTARTIT*securite.xlsx'))
        if not model_candidates:
            raise FileNotFoundError("Modèle ESTARTIT introuvable (ESTARTIT*securite.xlsx).")
        wb = openpyxl.load_workbook(model_candidates[0])
        ws = wb.active

        _restructure_plongee_header(ws)
        # Ligne 16 réservée aux aptitudes moniteurs (E1, E2, …) ; élèves décalés d'une ligne.
        ws.insert_rows(16)

        # En-tête
        ws['I1'] = seance.date.strftime('%d/%m/%Y')
        ws['I3'] = seance.directeur_plongee.nom_complet if seance.directeur_plongee else '-'
        if seance.lieu:
            site_label = f"SITE : {seance.lieu.nom}"
            if seance.lieu.ville:
                site_label = f"{site_label} - {seance.lieu.ville}"
            ws['V3'] = site_label
        else:
            ws['V3'] = "SITE :"

        # Colonnes palanquées (14 max dans le modèle, 3 colonnes fusionnées par palanquée).
        col_starts = ['U', 'X', 'AA', 'AD', 'AG', 'AJ', 'AM', 'AP', 'AS', 'AV', 'AY', 'BB', 'BE', 'BH']
        max_palanquees = len(col_starts)
        palanquees_export = palanquees[:max_palanquees]

        # Nettoyage entête colonnes.
        from openpyxl.styles import Alignment
        row_aptitudes_moniteurs = 16

        for col in col_starts:
            ws[f'{col}14'] = ''
            ws[f'{col}15'] = ''
            ws[f'{col}{row_aptitudes_moniteurs}'] = ''
            ws[f'{col}6'] = ''
            ws[f'{col}7'] = ''

        for idx, palanquee in enumerate(palanquees_export):
            col = col_starts[idx]
            encadrant_label = (
                f"{palanquee.encadrant.nom} {palanquee.encadrant.prenom}"
                if palanquee.encadrant
                else 'AUTONOMES'
            )
            ws[f'{col}14'] = ''
            ws[f'{col}15'] = encadrant_label
            ws[f'{col}15'].alignment = Alignment(
                text_rotation=90,
                horizontal='center',
                vertical='center',
                wrap_text=True,
            )
            if palanquee.encadrant:
                ws[f'{col}{row_aptitudes_moniteurs}'] = _niveau_court(palanquee.encadrant)
            else:
                ws[f'{col}{row_aptitudes_moniteurs}'] = ''
            ws[f'{col}{row_aptitudes_moniteurs}'].alignment = Alignment(
                horizontal='center',
                vertical='center',
            )
            ws[f'{col}6'] = palanquee.profondeur_max if palanquee.profondeur_max is not None else ''
            ws[f'{col}7'] = palanquee.duree if palanquee.duree is not None else ''

        _set_aptitude_moniteurs_title(ws, row_aptitudes_moniteurs)

        # Bordures colonnes R → fin des palanquées (R16:T16, U16:W16, …), comme les lignes élèves.
        from openpyxl.utils import column_index_from_string
        col_r = column_index_from_string('R')
        col_last_palanquee = column_index_from_string(col_starts[-1]) + 2
        _apply_row_borders_from_below(ws, row_aptitudes_moniteurs, col_r, col_last_palanquee)

        # Augmenter la hauteur de la ligne des noms moniteurs pour améliorer la lisibilité verticale.
        ws.row_dimensions[15].height = 85

        # Élèves en lignes (même logique que l'écran de création des palanquées).
        inscriptions = seance.inscriptions.select_related('personne').all()
        eleves = [
            i.personne
            for i in inscriptions
            if i.personne.statut == 'eleve' or (i.personne.statut == 'encadrant' and i.role_pour_seance == 'eleve')
        ]
        eleves = sorted(eleves, key=lambda e: (e.nom.upper(), e.prenom.upper()))

        row_start = 17
        row_end = 42
        row_capacity = row_end - row_start + 1
        eleves_export = eleves[:row_capacity]

        # Nettoyage de la zone élèves + matrice X
        for row in range(row_start, row_end + 1):
            ws[f'B{row}'] = ''
            ws[f'D{row}'] = ''
            ws[f'O{row}'] = ''
            ws[f'R{row}'] = ''
            for col in col_starts:
                ws[f'{col}{row}'] = ''

        # Index de ligne par élève
        eleve_row = {}
        for idx, eleve in enumerate(eleves_export, start=1):
            row = row_start + idx - 1
            eleve_row[eleve.id] = row
            ws[f'B{row}'] = idx
            ws[f'D{row}'] = f"{eleve.nom} {eleve.prenom}"
            ws[f'O{row}'] = _niveau_court(eleve)

        # Aptitudes + croix X par palanquée.
        for col_idx, palanquee in enumerate(palanquees_export):
            col = col_starts[col_idx]
            for pal_eleve in palanquee.palanqueeeleve_set.select_related('eleve').all():
                row = eleve_row.get(pal_eleve.eleve_id)
                if not row:
                    continue
                ws[f'{col}{row}'] = 'X'
                if pal_eleve.aptitude:
                    ws[f'R{row}'] = pal_eleve.aptitude

        # insert_rows(16) ne reporte pas les fusions sur la dernière ligne élève (42).
        from openpyxl.utils import column_index_from_string
        col_b = 2
        col_last_palanquee = column_index_from_string(col_starts[-1]) + 2
        for row in range(row_start, row_end + 1):
            if not _row_has_eleve_merges(ws, row):
                ref_row = row - 1 if row > row_start else row + 1
                _apply_ligne_eleve_merges(ws, row, col_starts)
                _copy_row_styles_from_reference(ws, row, ref_row, col_b, col_last_palanquee)

        output = BytesIO()
        wb.save(output)
        output.seek(0)
        return output

    seance = get_object_or_404(Seance, pk=seance_id)
    detail_redirect = redirect(_detail_route_name_for_seance(seance), pk=seance.id)

    if seance.est_sortie:
        try:
            output = _generate_sortie_security_sheet(seance)
        except FileNotFoundError as exc:
            messages.error(request, str(exc))
            return detail_redirect
        except Exception as exc:
            logging.exception("Erreur génération fiche sécurité sortie seance_id=%s", seance_id)
            messages.error(
                request,
                f"Impossible de générer la fiche de sécurité : {exc}",
            )
            return detail_redirect

        response = HttpResponse(
            output,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = (
            f'attachment; filename="APP_Fiche-secu_sortie_{seance.date.strftime("%Y-%m-%d")}.xlsx"'
        )
        return response

    from openpyxl.styles import PatternFill
    palanquees = list(seance.palanques.select_related('encadrant').prefetch_related('eleves'))
    modele_path = Path(settings.BASE_DIR) / 'fiche_securite_modele.xlsx'
    if not modele_path.exists():
        modele_path = Path('fiche_securite_modele.xlsx')
    if not modele_path.exists():
        messages.error(
            request,
            "Modèle de fiche de sécurité introuvable (fiche_securite_modele.xlsx). "
            "Vérifiez le déploiement Docker (rebuild nécessaire).",
        )
        return detail_redirect

    try:
        wb = openpyxl.load_workbook(modele_path)
        ws = wb.active

        # --- Champs fixes ---
        ws['D2'] = seance.date.strftime('%d/%m/%Y')
        ws['P2'] = seance.heure_debut.strftime('%Hh%M') if seance.heure_debut else "-"
        ws['AA2'] = seance.heure_fin.strftime('%Hh%M') if seance.heure_fin else "-"
        directeur = seance.directeur_plongee.nom_complet if seance.directeur_plongee else "-"
        ws['H5'] = directeur
        ws['H56'] = directeur
        # Présence du président
        ws['AC4'] = "Oui" if getattr(seance, 'presence_president', False) else "Non"

        # --- Mapping blocs palanquée ---
        bloc_map = [
            (18, 'A'), (18, 'M'), (18, 'Y'),
            (31, 'A'), (31, 'M'), (31, 'Y'),
            (44, 'A'), (44, 'M'), (44, 'Y'),
        ]
        niveau_col = {'A': 'J', 'M': 'V', 'Y': 'AH'}
        prof_col = {'A': 'F', 'M': 'R', 'Y': 'AD'}
        duree_col = {'A': 'J', 'M': 'V', 'Y': 'AH'}

        def niveau_encadrant_display(niveau):
            mapping = {
                'encadrant1': 'E1',
                'encadrant2': 'E2',
                'initiateur1': 'E1',
                'initiateur2': 'E2',
                'moniteur_federal1': 'E3',
                'moniteur_federal2': 'E4',
            }
            return mapping.get(niveau, niveau)

        # Découpage en tranches de 9 palanquées
        nb_blocs = (len(palanquees) + 8) // 9
        for bloc_idx in range(nb_blocs):
            if bloc_idx > 0:
                # Ajoute une nouvelle feuille à partir du modèle
                ws_new = wb.copy_worksheet(ws)
                ws_new.title = f"Fiche {bloc_idx+1}"
                ws = ws_new
                # Vider les cellules des blocs palanquées (9 blocs max)
                for idx in range(9):
                    if idx < len(bloc_map):
                        base_row, base_col = bloc_map[idx]
                        # Efface encadrant, niveau, profondeur, durée
                        ws[f'{base_col}{base_row}'] = ""
                        ws[f'{niveau_col[base_col]}{base_row}'] = ""
                        for i in range(4):
                            ws[f'{base_col}{base_row+2+i}'] = ""
                            ws[f'{niveau_col[base_col]}{base_row+2+i}'] = ""
                        ws[f'{prof_col[base_col]}{base_row+7}'] = ""
                        ws[f'{duree_col[base_col]}{base_row+7}'] = ""
            # Remplir les infos fixes à chaque feuille/bloc
            ws['D2'] = seance.date.strftime('%d/%m/%Y')
            ws['P2'] = seance.heure_debut.strftime('%Hh%M') if seance.heure_debut else "-"
            ws['AA2'] = seance.heure_fin.strftime('%Hh%M') if seance.heure_fin else "-"
            ws['H5'] = directeur
            ws['H56'] = directeur
            ws['AC4'] = "Oui" if getattr(seance, 'presence_president', False) else "Non"
            # Palanquées de ce bloc
            palanquees_bloc = palanquees[bloc_idx*9:(bloc_idx+1)*9]
            for idx, palanquee in enumerate(palanquees_bloc):
                base_row, base_col = bloc_map[idx]
                ws[f'{base_col}{base_row}'] = palanquee.encadrant.nom_complet if palanquee.encadrant else "AUTONOMES"
                niveau = palanquee.encadrant.niveau if palanquee.encadrant and hasattr(palanquee.encadrant, 'niveau') else "-"
                ws[f'{niveau_col[base_col]}{base_row}'] = niveau_encadrant_display(niveau)
                eleves = list(palanquee.eleves.all())
                for i in range(4):
                    nom_cell = f'{base_col}{base_row+2+i}'
                    niv_cell = f'{niveau_col[base_col]}{base_row+2+i}'
                    if i < len(eleves):
                        eleve = eleves[i]
                        ws[nom_cell] = f"{eleve.nom} {eleve.prenom}"
                        aptitude = "-"
                        palanquee_eleve = palanquee.palanqueeeleve_set.filter(eleve=eleve).first()
                        if palanquee_eleve and palanquee_eleve.aptitude:
                            aptitude = palanquee_eleve.get_aptitude_display()
                        ws[niv_cell] = aptitude
                    else:
                        ws[nom_cell] = ""
                        ws[niv_cell] = ""
                ws[f'{prof_col[base_col]}{base_row+7}'] = palanquee.profondeur_max if palanquee.profondeur_max else "-"
                ws[f'{duree_col[base_col]}{base_row+7}'] = palanquee.duree if palanquee.duree else "-"
            # Comptage adultes/enfants/total (sur la première feuille uniquement)
            if bloc_idx == 0:
                adultes = 0
                enfants = 0
                for palanquee in palanquees:
                    # Compter les élèves
                    for eleve in palanquee.eleves.all():
                        if hasattr(eleve, 'date_naissance') and eleve.date_naissance:
                            from datetime import date
                            age = (date.today() - eleve.date_naissance).days // 365
                            if age < 18:
                                enfants += 1
                            else:
                                adultes += 1
                        else:
                            adultes += 1
                    # Compter l'encadrant s'il existe
                    if palanquee.encadrant and hasattr(palanquee.encadrant, 'date_naissance') and palanquee.encadrant.date_naissance:
                        from datetime import date
                        age = (date.today() - palanquee.encadrant.date_naissance).days // 365
                        if age < 18:
                            enfants += 1
                        else:
                            adultes += 1
                    elif palanquee.encadrant:
                        adultes += 1
                total = adultes + enfants
                ws['AH57'] = adultes
                ws['AH58'] = enfants
                ws['AH59'] = total

        # Export
        output = BytesIO()
        wb.save(output)
        output.seek(0)
    except Exception as exc:
        logging.exception("Erreur génération fiche sécurité séance seance_id=%s", seance_id)
        messages.error(
            request,
            f"Impossible de générer la fiche de sécurité : {exc}",
        )
        return detail_redirect

    response = HttpResponse(output, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    date_str = seance.date.strftime("%Y-%m-%d")
    response['Content-Disposition'] = f'attachment; filename="APP_Fiche-secu_{date_str}.xlsx"'
    return response

def peut_voir_suivi(user, eleve_id):
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    if user.groups.filter(name='admin').exists():
        return True
    if user.groups.filter(name='codir').exists():
        return True
    if is_voyage(user):
        adherent = get_adherent_profile(user)
        return bool(adherent and adherent.id == int(eleve_id))
    if user.groups.filter(name='encadrant').exists():
        return True
    adherent = get_adherent_profile(user)
    return is_eleve_restreint(user) and adherent and adherent.id == eleve_id

def suivi_formation_eleve(request, eleve_id):
    if not peut_voir_suivi(request.user, int(eleve_id)):
        # Redirige l'élève vers sa propre fiche, les autres vers la liste des élèves
        if is_eleve_restreint(request.user):
            return redirect_eleve_home(request.user)
        elif is_voyage(request.user):
            return redirect('adherent_list')
        elif request.user.groups.filter(name='encadrant').exists():
            return redirect('eleve_list')
        else:
            return redirect('dashboard')
    return _suivi_formation_eleve(request, eleve_id)

def _resume_meilleure_evaluation(evaluations):
    """Note affichée d'un exercice : la plus haute (1 à 3).

    ``evaluations`` est triée de la plus récente à la plus ancienne.
    À note égale, on garde la plus récente pour le commentaire.
    Sans aucune note, on reprend la dernière évaluation (« Non réalisé »).
    """
    meilleure = None
    for evaluation in evaluations:
        if not evaluation.note:
            continue
        if meilleure is None or evaluation.note > meilleure.note:
            meilleure = evaluation
    source = meilleure if meilleure is not None else (evaluations[0] if evaluations else None)
    etoiles = source.note if source and source.note else 0
    commentaire = source.commentaire if source else ''
    raison = None if etoiles else (source.raison_non_realise if source else None)
    raison_display = (
        dict(EvaluationExercice.RAISON_NON_REALISE_CHOICES).get(raison, '') if raison else ''
    )
    return etoiles, commentaire, raison, raison_display


def _suivi_formation_eleve(request, eleve_id):
    eleve = get_object_or_404(Adherent, pk=eleve_id)
    # Récupérer toutes les sections de l'élève
    sections = eleve.sections.all()
    # Récupérer tous les groupes de compétences de ses sections
    groupes = GroupeCompetence.objects.filter(section__in=sections).prefetch_related('competences__exercices')
    # Toutes les évaluations, la plus récente en premier (le résumé retient la meilleure note)
    evals = EvaluationExercice.objects.filter(eleve=eleve, exercice__type=Exercice.TYPE_CLASSIQUE).order_by('-date_evaluation')
    # Historique par exercice
    historiques = {}
    for ex in Exercice.objects.filter(type=Exercice.TYPE_CLASSIQUE):
        historiques[ex.id] = list(EvaluationExercice.objects.filter(eleve=eleve, exercice=ex).order_by('-date_evaluation'))
    # Exercices qui ont déjà une validation DT (pour masquer le bouton)
    validation_dt_exercice_ids = set(
        EvaluationExercice.objects.filter(
            eleve=eleve,
            palanquee__isnull=True,
            exercice__type=Exercice.TYPE_CLASSIQUE,
        ).values_list('exercice_id', flat=True)
    )
    progression = []
    for groupe in groupes:
        groupe_data = {'groupe': groupe, 'competences': [], 'etoile_groupe': True}
        for comp in groupe.competences.all():
            comp_data = {'competence': comp, 'exercices': [], 'etoile_competence': True}
            for ex in comp.exercices.filter(type=Exercice.TYPE_CLASSIQUE):
                etoiles, commentaire, raison, raison_display = _resume_meilleure_evaluation(
                    historiques.get(ex.id, [])
                )
                comp_data['exercices'].append({
                    'exercice': ex,
                    'etoiles': etoiles,
                    'commentaire': commentaire,
                    'raison': raison,
                    'raison_display': raison_display,
                    'has_validation_dt': ex.id in validation_dt_exercice_ids,
                })
                if etoiles < 3:
                    comp_data['etoile_competence'] = False
            # Si la compétence n'a aucun exercice, elle n'est pas validée
            if not comp_data['exercices']:
                comp_data['etoile_competence'] = False
            groupe_data['competences'].append(comp_data)
            if not comp_data['etoile_competence']:
                groupe_data['etoile_groupe'] = False
        progression.append(groupe_data)
    # Résumé
    nb_groupes = len(progression)
    nb_groupes_valides = sum(1 for g in progression if g['etoile_groupe'])
    nb_competences = sum(len(g['competences']) for g in progression)
    nb_competences_valides = sum(1 for g in progression for c in g['competences'] if c['etoile_competence'])
    context = {
        'eleve': eleve,
        'progression': progression,
        'nb_groupes': nb_groupes,
        'nb_groupes_valides': nb_groupes_valides,
        'nb_competences': nb_competences,
        'nb_competences_valides': nb_competences_valides,
        'evals': evals,  # debug
        'range3': [1, 2, 3],
        'historiques': historiques,
    }
    return render(request, 'gestion/suivi_formation_eleve.html', context)


def _build_suivi_formation_pdf(eleve, progression, historiques, titre="SUIVI DE"):
    """Construit le contenu PDF du suivi (même structure que la page)."""
    from django.utils import timezone
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=1.5*cm, rightMargin=1.5*cm, topMargin=1.5*cm, bottomMargin=1.5*cm)
    elements = []
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle('Title', parent=styles['Heading1'], fontSize=14, spaceAfter=12, alignment=TA_CENTER)
    date_style = ParagraphStyle('DateGen', parent=styles['Normal'], alignment=TA_CENTER)
    section_style = ParagraphStyle('Section', parent=styles['Normal'], alignment=TA_CENTER, spaceAfter=4)
    stats_style = ParagraphStyle('Stats', parent=styles['Normal'], fontSize=8, alignment=TA_CENTER, spaceBefore=12, spaceAfter=0)
    heading_style = ParagraphStyle('Heading', parent=styles['Heading2'], fontSize=11, spaceAfter=6, spaceBefore=12)
    sub_style = ParagraphStyle('Sub', parent=styles['Normal'], fontSize=10, spaceAfter=4, spaceBefore=8, leftIndent=20)
    exercice_style = ParagraphStyle('Exercice', parent=styles['Normal'], fontSize=9, spaceAfter=2, spaceBefore=10, leftIndent=40)
    hist_style = ParagraphStyle('Hist', parent=styles['Normal'], fontSize=9, spaceAfter=2, leftIndent=40)

    date_gen = timezone.now().strftime('%d/%m/%Y à %H:%M')
    elements.append(Paragraph(f"Généré le : {date_gen}", date_style))
    elements.append(Spacer(1, 12))
    elements.append(Paragraph(f"<b>{titre} :</b> {eleve.nom_complet.upper()}", title_style))
    sections_names = ", ".join(s.get_nom_display() for s in eleve.sections.all()) or "-"
    elements.append(Paragraph(f"<b>SECTION(S) :</b> {sections_names}", section_style))
    nb_groupes = len(progression)
    nb_groupes_valides = sum(1 for g in progression if g['etoile_groupe'])
    nb_competences = sum(len(g['competences']) for g in progression)
    nb_competences_valides = sum(1 for g in progression for c in g['competences'] if c['etoile_competence'])
    stats_text = f"<b>{nb_groupes_valides}/{nb_groupes} groupe(s) validé(s)</b><br/><b>{nb_competences_valides}/{nb_competences} compétence(s) validée(s)</b>"
    elements.append(Paragraph(stats_text, stats_style))
    elements.append(Spacer(1, 12))

    for g in progression:
        statut_g = "Validé" if g['etoile_groupe'] else "En cours"
        coche_g = '<font color="#28a745" size="18"> ✓</font>' if g['etoile_groupe'] else ''
        elements.append(Paragraph(f"<b>{g['groupe'].intitule}</b> — {statut_g}{coche_g}", heading_style))
        for c in g['competences']:
            statut_c = "validée" if c['etoile_competence'] else "en cours"
            coche = '<font color="#28a745" size="18"> ✓</font>' if c['etoile_competence'] else ''
            elements.append(Paragraph(f"<b>{c['competence'].nom}</b> — {statut_c}{coche}", sub_style))
            for e in c['exercices']:
                n = e['etoiles'] or 0
                if n:
                    etoiles_texte = '<font color="#E6B800">' + "★" * n + '</font>'
                else:
                    etoiles_texte = ''
                elements.append(Paragraph(f"<b>{e['exercice'].nom}</b> — {etoiles_texte}", exercice_style))
                hist_list = historiques.get(e['exercice'].id, [])
                for h in hist_list:
                    date_str = (h.date_evaluation.strftime('%d/%m/%Y') if getattr(h, 'date_evaluation', None) else '-')
                    if getattr(h, 'palanquee', None) and getattr(h.palanquee, 'seance', None):
                        date_str = h.palanquee.seance.date.strftime('%d/%m/%Y')
                    moniteur = (getattr(h, 'encadrant', None) and h.encadrant.nom_complet) or "Validé par le DT"
                    comm = (getattr(h, 'commentaire', None) or '').replace('<', ' ').replace('>', ' ')
                    note = getattr(h, 'note', None) or 0
                    if note:
                        note_texte = '<font color="#6c7570">' + ('★' * note) + '</font>'
                    elif getattr(h, 'raison_non_realise', None):
                        libelle = dict(EvaluationExercice.RAISON_NON_REALISE_CHOICES).get(h.raison_non_realise, '')
                        note_texte = f'Non réalisé : {libelle}'
                    else:
                        note_texte = ''
                    milieu = f" — {note_texte}" if note_texte else ''
                    elements.append(Paragraph(
                        f"Date : {date_str}{milieu} — Moniteur : {moniteur} — {comm}",
                        hist_style,
                    ))
            elements.append(Spacer(1, 4))
        elements.append(Spacer(1, 8))
    doc.build(elements)
    buffer.seek(0)
    return buffer.getvalue()


def _build_suivi_formation_data(eleve, exercice_type=Exercice.TYPE_CLASSIQUE):
    sections = eleve.sections.all()
    groupes = GroupeCompetence.objects.filter(section__in=sections).prefetch_related('competences__exercices')

    historiques = {}
    for ex in Exercice.objects.filter(type=exercice_type):
        historiques[ex.id] = list(
            EvaluationExercice.objects.filter(eleve=eleve, exercice=ex).order_by('-date_evaluation')
        )

    validation_dt_exercice_ids = set()
    if exercice_type == Exercice.TYPE_CLASSIQUE:
        validation_dt_exercice_ids = set(
            EvaluationExercice.objects.filter(
                eleve=eleve,
                palanquee__isnull=True,
                exercice__type=Exercice.TYPE_CLASSIQUE,
            ).values_list('exercice_id', flat=True)
        )

    progression = []
    for groupe in groupes:
        groupe_data = {'groupe': groupe, 'competences': [], 'etoile_groupe': True}
        for comp in groupe.competences.all():
            comp_data = {'competence': comp, 'exercices': [], 'etoile_competence': True}
            for ex in comp.exercices.filter(type=exercice_type):
                etoiles, commentaire, raison, raison_display = _resume_meilleure_evaluation(
                    historiques.get(ex.id, [])
                )
                comp_data['exercices'].append({
                    'exercice': ex, 'etoiles': etoiles, 'commentaire': commentaire,
                    'raison': raison, 'raison_display': raison_display,
                    'has_validation_dt': ex.id in validation_dt_exercice_ids,
                })
                if etoiles < 3:
                    comp_data['etoile_competence'] = False
            if not comp_data['exercices']:
                comp_data['etoile_competence'] = False
            groupe_data['competences'].append(comp_data)
            if not comp_data['etoile_competence']:
                groupe_data['etoile_groupe'] = False
        progression.append(groupe_data)

    return progression, historiques


@login_required
def suivi_formation_eleve_pdf(request, eleve_id):
    """Génère un PDF du suivi de formation (ouvre dans un nouvel onglet)."""
    if not peut_voir_suivi(request.user, int(eleve_id)):
        if is_eleve_restreint(request.user):
            return redirect_eleve_home(request.user)
        elif is_voyage(request.user):
            return redirect('adherent_list')
        elif request.user.groups.filter(name='encadrant').exists():
            return redirect('eleve_list')
        else:
            return redirect('dashboard')
    eleve = get_object_or_404(Adherent, pk=eleve_id)
    progression, historiques = _build_suivi_formation_data(eleve)
    pdf_content = _build_suivi_formation_pdf(eleve, progression, historiques)
    response = HttpResponse(pdf_content, content_type='application/pdf')
    response['Content-Disposition'] = 'inline; filename="suivi_formation_{}.pdf"'.format(eleve.nom_complet.replace(' ', '_'))
    return response


@login_required
def suivi_evaluations_exercices_eleve_pdf(request, eleve_id):
    """Génère un PDF du suivi des exercices d'évaluation (ouvre dans un nouvel onglet)."""
    if not peut_voir_suivi(request.user, int(eleve_id)):
        if is_eleve_restreint(request.user):
            return redirect_eleve_home(request.user)
        elif is_voyage(request.user):
            return redirect('adherent_list')
        elif request.user.groups.filter(name='encadrant').exists():
            return redirect('eleve_list')
        else:
            return redirect('dashboard')
    eleve = get_object_or_404(Adherent, pk=eleve_id)
    progression, historiques = _build_suivi_formation_data(eleve, exercice_type=Exercice.TYPE_EVALUATION)
    pdf_content = _build_suivi_formation_pdf(
        eleve,
        progression,
        historiques,
        titre="SUIVI ÉVALUATIONS",
    )
    response = HttpResponse(pdf_content, content_type='application/pdf')
    response['Content-Disposition'] = 'inline; filename="suivi_evaluations_{}.pdf"'.format(
        eleve.nom_complet.replace(' ', '_')
    )
    return response


@login_required
@staff_member_required
@require_POST
def validation_dt_eleve_exercice(request, eleve_id, exercice_id):
    """Crée une évaluation à 3 étoiles pour l'élève et l'exercice (validation DT). Ne fait rien si une validation DT existe déjà."""
    from django.utils import timezone
    eleve = get_object_or_404(Adherent, pk=eleve_id)
    exercice = get_object_or_404(Exercice, pk=exercice_id, type=Exercice.TYPE_CLASSIQUE)
    if EvaluationExercice.objects.filter(eleve=eleve, exercice=exercice, palanquee__isnull=True).exists():
        messages.info(request, f"Une validation DT existe déjà pour l'exercice {exercice.nom}.")
        return redirect('suivi_formation_eleve', eleve_id=eleve_id)
    date_validation = timezone.now()
    commentaire = f"Validé par le DT le {date_validation.strftime('%d/%m/%Y')}"
    EvaluationExercice.objects.create(
        eleve=eleve,
        exercice=exercice,
        note=3,
        commentaire=commentaire,
        palanquee=None,
        encadrant=None,
    )
    messages.success(request, f"Validation DT enregistrée pour {exercice.nom}.")
    return redirect('suivi_formation_eleve', eleve_id=eleve_id)


@login_required
@staff_member_required
def admin_inscription_seance(request, seance_id):
    seance = get_object_or_404(Seance, pk=seance_id)
    if not request.user.is_staff:
        return redirect(_detail_route_name_for_seance(seance), pk=seance_id)
    if request.method == 'POST':
        print('--- ADMIN INSCRIPTION DEBUG ---')
        print('POST:', dict(request.POST))
        print('FILES:', dict(request.FILES))
        form = AdminInscriptionSeanceForm(request.POST, request.FILES)
        print('Form is valid:', form.is_valid())
        if form.is_valid():
            adherent = form.cleaned_data.get('adherent')
            print('adherent:', adherent)
            if adherent:
                personne = adherent
            else:
                print('form.cleaned_data:', {k: v for k, v in form.cleaned_data.items()})
                # Créer un non adhérent avec tous les champs du formulaire
                personne, created = Adherent.objects.get_or_create(
                    nom=form.cleaned_data['nom'],
                    prenom=form.cleaned_data['prenom'],
                    email=form.cleaned_data['email'],
                    defaults={
                        'type_personne': 'non_adherent',
                        'date_naissance': form.cleaned_data.get('date_naissance'),
                        'adresse': form.cleaned_data.get('adresse', ''),
                        'code_postal': form.cleaned_data.get('code_postal', ''),
                        'ville': form.cleaned_data.get('ville', ''),
                        'telephone': form.cleaned_data.get('telephone', ''),
                        'numero_licence': form.cleaned_data.get('numero_licence', ''),
                        'assurance': form.cleaned_data.get('assurance', ''),
                        'date_delivrance_caci': form.cleaned_data.get('date_delivrance_caci'),
                        'niveau': form.cleaned_data.get('niveau', ''),
                        'statut': form.cleaned_data.get('statut', 'eleve'),
                    }
                )
                print('Adherent created:', created, 'id:', personne.id)
                # Gérer le fichier CACI et la photo après création/mise à jour
                caci_file = form.cleaned_data.get('caci_fichier')
                print('caci_fichier in cleaned_data:', caci_file)
                if caci_file:
                    personne.caci_fichier = caci_file
                    print('caci_fichier affecté à personne')
                if 'photo' in form.cleaned_data:
                    photo_file = form.cleaned_data.get('photo')
                    print('photo in cleaned_data:', photo_file)
                    if photo_file:
                        personne.photo = photo_file
                        print('photo affectée à personne')
                if not created:
                    for field in ['date_naissance', 'adresse', 'code_postal', 'ville', 'telephone', 'numero_licence', 'assurance', 'date_delivrance_caci', 'niveau', 'statut']:
                        value = form.cleaned_data.get(field)
                        if value:
                            setattr(personne, field, value)
                    personne.type_personne = 'non_adherent'
                try:
                    personne.save()
                    print('personne.save() OK')
                except Exception as e:
                    print('ERREUR personne.save():', e)
                sections = form.cleaned_data.get('sections')
                if sections is not None:
                    personne.sections.set(sections)
            # Créer l'inscription si pas déjà inscrite
            from .models import InscriptionSeance
            covoiturage = form.cleaned_data.get('covoiturage', '')
            lieu_covoiturage = form.cleaned_data.get('lieu_covoiturage', '')
            if not InscriptionSeance.objects.filter(seance=seance, personne=personne).exists():
                InscriptionSeance.objects.create(
                    seance=seance,
                    personne=personne,
                    covoiturage=covoiturage,
                    lieu_covoiturage=lieu_covoiturage
                )
                messages.success(request, f"{personne.nom} {personne.prenom} inscrit à la séance.")
            else:
                messages.info(request, f"{personne.nom} {personne.prenom} est déjà inscrit à cette séance.")
            return redirect(_detail_route_name_for_seance(seance), pk=seance_id)
    else:
        form = AdminInscriptionSeanceForm()
    return render(
        request,
        'gestion/admin_inscription_seance.html',
        {
            'form': form,
            'seance': seance,
            'titre_objet': 'Sortie' if _is_sortie(seance) else 'Séance',
            'detail_url_name': _detail_route_name_for_seance(seance),
        },
    )

@csrf_exempt
@require_http_methods(["GET"])
@login_required
def get_palanquees_seance(request, seance_id):
    """API pour récupérer les palanquées d'une séance avec leurs élèves"""
    try:
        seance = get_object_or_404(Seance, pk=seance_id)
        palanquees = seance.palanques.all().select_related('encadrant', 'section').prefetch_related('eleves')
        
        palanquees_data = []
        for pal in palanquees:
            eleves_data = [{'id': e.id, 'nom': e.nom, 'prenom': e.prenom} for e in pal.eleves.all()]
            palanquees_data.append({
                'id': pal.id,
                'nom': pal.nom,
                'encadrant': pal.encadrant.nom_complet if pal.encadrant else 'Non défini',
                'eleves': eleves_data
            })
        
        return JsonResponse({'success': True, 'palanquees': palanquees_data})
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)})

@csrf_exempt
@require_POST
@login_required
def dupliquer_exercices_palanquee(request):
    import json
    try:
        data = json.loads(request.body)
        source_id = int(data.get('source'))
        cibles = [int(cid) for cid in data.get('cibles', [])]
        source = Palanquee.objects.get(pk=source_id)
        exercices = list(source.exercices_prevus_pour_seance())
        for cible_id in cibles:
            cible = Palanquee.objects.get(pk=cible_id)
            cible.exercices_prevus.set(exercices)
            cible.save()
        return JsonResponse({'success': True})
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)})

@csrf_exempt
@require_POST
@login_required
def changer_role_inscription_seance(request, seance_id):
    import json
    from django.http import JsonResponse
    from .models import InscriptionSeance
    
    try:
        data = json.loads(request.body)
        inscription_id = int(data.get('inscription_id'))
        role = data.get('role')
        
        # Vérifier que le rôle est valide
        if role not in ['encadrant', 'eleve']:
            return JsonResponse({'success': False, 'error': 'Rôle invalide'})
        
        # Récupérer l'inscription
        inscription = get_object_or_404(InscriptionSeance, pk=inscription_id, seance_id=seance_id)
        
        # Vérifier que la personne est bien un encadrant
        if inscription.personne.statut != 'encadrant':
            return JsonResponse({'success': False, 'error': 'Cette fonctionnalité est uniquement pour les encadrants'})
        
        # Sauvegarder l'ancien rôle pour le retour en cas d'erreur
        ancien_role = inscription.role_pour_seance
        
        # Mettre à jour le rôle
        inscription.role_pour_seance = role
        inscription.save()
        
        return JsonResponse({'success': True, 'role': role})
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e), 'previous_role': ancien_role if 'ancien_role' in locals() else 'encadrant'})

@login_required
def api_corps_mail_pdf_palanquees(request):
    """Retourne le corps HTML mémorisé (ou le défaut) pour préremplir l’éditeur du mail PDF palanquées."""
    singleton = CorpsMailPdfPalanquees.get_singleton()
    stored = (singleton.corps_html or '').strip()
    corps_html = stored if stored else DEFAULT_CORPS_MAIL_PDF_PALANQUEES
    corps_html = html_lib.unescape(corps_html)
    return JsonResponse({'corps_html': corps_html})


def _envoi_pdf_palanquees_wants_json(request):
    accept = (request.headers.get('Accept') or '').lower()
    return 'application/json' in accept


@csrf_exempt
@require_POST
@login_required
def envoyer_pdf_palanquees_encadrants(request, seance_id):
    seance = get_object_or_404(Seance, pk=seance_id)
    wants_json = _envoi_pdf_palanquees_wants_json(request)
    detail_route_name = _detail_route_name_for_seance(seance)
    redirect_url = reverse(detail_route_name, kwargs={'pk': seance_id})

    if request.method != 'POST':
        messages.warning(
            request,
            "Utilisez le bouton « Générer et envoyer PDF à tous les encadrants » sur la page de la séance pour rédiger le message.",
        )
        return redirect(detail_route_name, pk=seance_id)
    try:
        payload = json.loads(request.body.decode('utf-8') or '{}')
    except json.JSONDecodeError:
        payload = {}
    corps_html = (payload.get('corps_html') or '').strip()
    # CKEditor / HTML peuvent transformer les quotes en entités (ex: &quot;).
    # On les "décode" avant de valider/rendre la syntaxe Django.
    corps_html = html_lib.unescape(corps_html)
    if not corps_html:
        msg = "Le contenu du message ne peut pas être vide."
        messages.error(request, msg)
        if wants_json:
            return JsonResponse(
                {'ok': False, 'messages': [msg], 'redirect_url': redirect_url},
                status=400,
            )
        return redirect(detail_route_name, pk=seance_id)
    # Valider la syntaxe du template Django une fois
    django_engine = engines['django']
    try:
        django_engine.from_string(corps_html)
    except Exception as e:
        msg = f"Erreur dans le contenu du message (syntaxe des variables ou du modèle) : {e}"
        messages.error(request, msg)
        if wants_json:
            return JsonResponse(
                {'ok': False, 'messages': [msg], 'redirect_url': redirect_url},
                status=400,
            )
        return redirect(detail_route_name, pk=seance_id)
    # Mémoriser pour les prochaines séances
    singleton = CorpsMailPdfPalanquees.get_singleton()
    singleton.corps_html = corps_html
    singleton.save(update_fields=['corps_html'])

    palanquees = seance.palanques.all()
    nb_envoyes = 0
    erreurs = []
    destinataires_envoyes = []
    cc = getattr(settings, 'EMAIL_CC_DEFAULT', [])
    signature_html = get_signature_html()
    signature_img_path = os.path.join(settings.BASE_DIR, 'static', 'Signature_mouss.png')
    fiche_previsionnelle = None
    if seance.fiche_securite_previsionnelle:
        try:
            with open(seance.fiche_securite_previsionnelle.path, 'rb') as f:
                fiche_previsionnelle = (
                    os.path.basename(seance.fiche_securite_previsionnelle.name),
                    f.read(),
                )
        except Exception as e:
            erreurs.append(f"Fiche de sécu prévisionnelle : impossible de joindre le fichier ({str(e)}).")

    for palanquee in palanquees:
        encadrant = palanquee.encadrant
        if not encadrant or not encadrant.email:
            continue
        buffer = BytesIO()
        write_palanquee_pdf(buffer, palanquee)
        buffer.seek(0)
        # Corps du mail : template Django + signature
        subject = f"Fiche palanquée - {palanquee.nom} ({seance.date})"
        try:
            tpl = django_engine.from_string(corps_html)
            rendered_main_html = tpl.render({'palanquee': palanquee, 'seance': seance})
        except Exception as e:
            erreurs.append(f"{encadrant.nom_complet} (rendu du message) : {str(e)}")
            continue
        body_html = f"{rendered_main_html}{signature_html}"
        body_plain = strip_tags(rendered_main_html).strip()
        if not body_plain:
            body_plain = strip_tags(body_html).strip() or '(message vide)'
        email = EmailMultiAlternatives(subject, body_plain, to=[encadrant.email], cc=cc)
        email.attach(f"fiche_palanquee_{palanquee.seance.date}_{palanquee.encadrant.nom_complet}.pdf", buffer.read(), 'application/pdf')
        if fiche_previsionnelle:
            email.attach(fiche_previsionnelle[0], fiche_previsionnelle[1], 'application/octet-stream')
        for eleve in palanquee.eleves.all():
            try:
                progression_eleve, historiques_eleve = _build_suivi_formation_data(eleve)
                pdf_suivi_eleve = _build_suivi_formation_pdf(eleve, progression_eleve, historiques_eleve)
                email.attach(
                    f"suivi_formation_{eleve.nom_complet.replace(' ', '_')}.pdf",
                    pdf_suivi_eleve,
                    'application/pdf'
                )
            except Exception as e:
                erreurs.append(
                    f"{encadrant.nom_complet} - {eleve.nom_complet} : impossible de générer le PDF de suivi ({str(e)})."
                )
        email.attach_alternative(body_html, "text/html")
        if os.path.exists(signature_img_path):
            with open(signature_img_path, 'rb') as img:
                mime_img = MIMEImage(img.read(), _subtype='png')
                mime_img.add_header('Content-ID', '<signature_mouss2>')
                mime_img.add_header('Content-Disposition', 'inline', filename='Signature_mouss2.png')
                email.attach(mime_img)
        try:
            email.send()
            nb_envoyes += 1
            destinataires_envoyes.append({
                'nom': encadrant.nom,
                'prenom': encadrant.prenom,
                'email': encadrant.email,
                'palanquee': palanquee.nom
            })
        except Exception as e:
            erreurs.append(f"{encadrant.nom_complet} : {str(e)}")
    if destinataires_envoyes:
        request.session['destinataires_pdf_envoyes'] = destinataires_envoyes
        request.session['destinataires_pdf_export'] = {
            'destinataires': destinataires_envoyes,
            'seance_id': seance_id,
            'date_seance': seance.date.strftime('%d/%m/%Y'),
            'lieu': str(seance.lieu.nom) if seance.lieu else ''
        }
    # Messages Django (affichés après rechargement de la page séance)
    confirmation_lignes = []
    if nb_envoyes:
        succ = f"{nb_envoyes} PDF envoyés aux encadrants."
        messages.success(request, succ)
        confirmation_lignes.append(succ)
    elif not erreurs:
        avert = (
            "Aucun PDF envoyé : vérifiez qu'il existe des palanquées avec un encadrant "
            "disposant d'une adresse e-mail."
        )
        messages.warning(request, avert)
        confirmation_lignes.append(avert)
    if erreurs:
        err_msg = "Erreurs lors de l'envoi : " + ", ".join(erreurs)
        messages.error(request, err_msg)
        confirmation_lignes.append(err_msg)

    if wants_json:
        return JsonResponse(
            {
                'ok': True,
                'nb_envoyes': nb_envoyes,
                'messages': confirmation_lignes,
                'erreurs_detail': erreurs,
                'redirect_url': redirect_url,
            }
        )
    return redirect(detail_route_name, pk=seance_id)

@login_required
def envoyer_mail_covoiturage(request, seance_id):
    seance = get_object_or_404(Seance, pk=seance_id)
    inscriptions = seance.inscriptions.select_related('personne')
    conducteurs = [ins for ins in inscriptions if ins.covoiturage == 'propose']
    passagers = [ins for ins in inscriptions if ins.covoiturage == 'besoin']
    if not conducteurs or not passagers:
        messages.warning(request, "Aucun conducteur ou aucun passager à notifier.")
        return redirect('seance_detail', pk=seance_id)
    tableau = "<table border='1' cellpadding='6' cellspacing='0' style='font-size: 16px; border-collapse: collapse;'><tr style='background-color: #f0f0f0;'><th style='padding: 8px;'>Nom</th><th style='padding: 8px;'>Prénom</th><th style='padding: 8px;'>Email</th><th style='padding: 8px;'>Téléphone</th><th style='padding: 8px;'>Lieu</th></tr>"
    for ins in conducteurs:
        tableau += f"<tr><td style='padding: 8px;'>{ins.personne.nom}</td><td style='padding: 8px;'>{ins.personne.prenom}</td><td style='padding: 8px;'>{ins.personne.email}</td><td style='padding: 8px;'>{ins.personne.telephone}</td><td style='padding: 8px;'>{ins.lieu_covoiturage or ''}</td></tr>"
    tableau += "</table>"

    tableau2 = "<table border='1' cellpadding='6' cellspacing='0' style='font-size: 16px; border-collapse: collapse;'><tr style='background-color: #f0f0f0;'><th style='padding: 8px;'>Nom</th><th style='padding: 8px;'>Prénom</th><th style='padding: 8px;'>Email</th><th style='padding: 8px;'>Téléphone</th><th style='padding: 8px;'>Lieu</th></tr>"
    for ins in passagers:
        tableau2 += f"<tr><td style='padding: 8px;'>{ins.personne.nom}</td><td style='padding: 8px;'>{ins.personne.prenom}</td><td style='padding: 8px;'>{ins.personne.email}</td><td style='padding: 8px;'>{ins.personne.telephone}</td><td style='padding: 8px;'>{ins.lieu_covoiturage or ''}</td></tr>"
    tableau2 += "</table>"
    cc = getattr(settings, 'EMAIL_CC_COVOIT', [])
    signature_html = get_signature_html()
    signature_img_path = os.path.join(settings.BASE_DIR, 'static', 'Signature_mouss2.png')
    nb_envoyes = 0
    erreurs = []
    # Liste pour stocker les destinataires qui ont reçu le mail
    destinataires_envoyes = []
    for ins in passagers:
        if not ins.personne.email:
            continue
        subject = f"Covoiturage pour la séance du {seance.date.strftime('%d/%m/%Y')}"
        body_html = f"<div style='font-size: 16px;'><p>Bonjour {ins.personne.prenom},</p><p>Voici la liste des personnes qui <b style='color:red'>proposent</b> du covoiturage pour la séance du {seance.date.strftime('%d/%m/%Y')} :</p>{tableau}<p>Voici la liste des personnes qui <b style='color:red'>sont en demande</b> de covoiturage :</p>{tableau2}<p>Merci de contacter directement les conducteurs pour organiser ton déplacement.</p><p>Subaquatiquement,</p></div>" + signature_html
        email = EmailMultiAlternatives(subject, '', to=[ins.personne.email], cc=cc)
        email.attach_alternative(body_html, "text/html")
        if os.path.exists(signature_img_path):
            with open(signature_img_path, 'rb') as img:
                mime_img = MIMEImage(img.read(), _subtype='png')
                mime_img.add_header('Content-ID', '<signature_mouss2>')
                mime_img.add_header('Content-Disposition', 'inline', filename='Signature_mouss2.png')
                email.attach(mime_img)
        try:
            email.send()
            nb_envoyes += 1
            # Ajouter le destinataire à la liste
            destinataires_envoyes.append({
                'nom': ins.personne.nom,
                'prenom': ins.personne.prenom,
                'email': ins.personne.email,
                'role': 'Passager'
            })
        except Exception as e:
            erreurs.append(f"{ins.personne.nom} {ins.personne.prenom} : {str(e)}")

    for ins in conducteurs:
        if not ins.personne.email:
            continue
        subject = f"Covoiturage pour la séance du {seance.date.strftime('%d/%m/%Y')}"
        body_html = f"<div style='font-size: 16px;'><p>Bonjour {ins.personne.prenom},</p><p>Voici la liste des personnes qui <b style='color:red'>proposent</b> du covoiturage pour la séance du {seance.date.strftime('%d/%m/%Y')} :</p>{tableau}<p>Voici la liste des personnes qui <b style='color:red'>sont en demande</b> de covoiturage :</p>{tableau2}<p>Merci de contacter directement les conducteurs pour organiser ton déplacement.</p><p>Subaquatiquement,</p></div>" + signature_html
        email = EmailMultiAlternatives(subject, '', to=[ins.personne.email], cc=cc)
        email.attach_alternative(body_html, "text/html")
        if os.path.exists(signature_img_path):
            with open(signature_img_path, 'rb') as img:
                mime_img = MIMEImage(img.read(), _subtype='png')
                mime_img.add_header('Content-ID', '<signature_mouss2>')
                mime_img.add_header('Content-Disposition', 'inline', filename='Signature_mouss2.png')
                email.attach(mime_img)
        try:
            email.send()
            nb_envoyes += 1
            # Ajouter le destinataire à la liste
            destinataires_envoyes.append({
                'nom': ins.personne.nom,
                'prenom': ins.personne.prenom,
                'email': ins.personne.email,
                'role': 'Conducteur'
            })
        except Exception as e:
            erreurs.append(f"{ins.personne.nom} {ins.personne.prenom} : {str(e)}")

    # Stocker la liste des destinataires dans la session pour l'affichage
    if destinataires_envoyes:
        request.session['destinataires_covoiturage_envoyes'] = destinataires_envoyes
        # Stocker aussi dans la session pour l'export Excel
        request.session['destinataires_covoiturage_export'] = {
            'destinataires': destinataires_envoyes,
            'seance_id': seance_id,
            'date_seance': seance.date.strftime('%d/%m/%Y'),
            'lieu': str(seance.lieu.nom) if seance.lieu else ''
        }

    if nb_envoyes:
        messages.success(request, f"{nb_envoyes} mails de covoiturage envoyés.")
    if erreurs:
        messages.error(request, "Erreurs lors de l'envoi : " + ", ".join(erreurs))
    return redirect('seance_detail', pk=seance_id)

@csrf_exempt
@require_POST
@login_required
def envoyer_mail_inscription(request):
    import json
    from email.mime.image import MIMEImage
    try:
        data = json.loads(request.body)
        email = data.get('email')
        if not email:
            return JsonResponse({'success': False, 'error': 'Adresse email manquante.'})
        url = request.build_absolute_uri('/adherents/inscription/2025-2026/')
        subject = "Finalisation de ton inscription - Aquadémie Paris Plongée"
        signature_html = get_signature_html()
        signature_img_path = os.path.join(settings.BASE_DIR, 'static', 'Signature_mouss2.png')
        body_html = f"""
Bonjour,<br><br>
Je constate que tu as procédé à ton inscription sur HelloAsso et que tu as omis de renseigner le formulaire de l'étape n°1.<br>
<span style='color:red;font-weight:bold;'>Pour le moment tu n'as pas la possibilité de t'inscrire aux fosses.</span><br><br>
Pour y remédier, il faut finaliser ton inscription et renseigner ce formulaire : <a href='{url}'>{url}</a><br><br>
Je t'en remercie par avance.<br><br>
Subaquatiquement,<br>
""" + signature_html
        cc = getattr(settings, 'EMAIL_CC_DEFAULT', [])
        email_obj = EmailMultiAlternatives(subject, '', to=[email], cc=cc)
        email_obj.attach_alternative(body_html, "text/html")
        if os.path.exists(signature_img_path):
            with open(signature_img_path, 'rb') as img:
                mime_img = MIMEImage(img.read(), _subtype='png')
                mime_img.add_header('Content-ID', '<signature_mouss2>')
                mime_img.add_header('Content-Disposition', 'inline', filename='Signature_mouss2.png')
                email_obj.attach(mime_img)
        email_obj.send()
        return JsonResponse({'success': True})
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)})

@login_required
def valider_caci(request, adherent_id):
    adherent = get_object_or_404(Adherent, pk=adherent_id)
    if request.method == 'POST':
        adherent.caci_valide = True
        adherent.save()
        messages.success(request, f"CACI validé pour {adherent.nom} {adherent.prenom}.")
    return redirect('dashboard')


@login_required
def valider_hello_asso(request, adherent_id):
    adherent = get_object_or_404(Adherent, pk=adherent_id)
    if request.method == 'POST':
        adherent.inscription_hello_asso = True
        adherent.save()
        messages.success(
            request,
            f"Inscription Hello Asso marquée comme réalisée pour {adherent.nom} {adherent.prenom}.",
        )
    return redirect('dashboard')

@login_required
def envoyer_liens_evaluation_encadrants(request, seance_id):
    seance = get_object_or_404(Seance, pk=seance_id)
    nb_envoyes = 0
    erreurs = []
    # Liste pour stocker les destinataires qui ont reçu le mail
    destinataires_envoyes = []
    for palanquee in seance.palanques.all():
        encadrant = palanquee.encadrant
        if not encadrant or not encadrant.email:
            erreurs.append(f"{palanquee.nom} : pas d'encadrant ou d'email")
            continue
        # Chercher un lien d'évaluation actif ou en créer un
        from .models import LienEvaluation
        lien = LienEvaluation.objects.filter(palanquee=palanquee, date_expiration__gte=timezone.now()).last()
        if not lien:
            # Créer un nouveau lien
            import uuid
            from datetime import timedelta
            expiration_date = timezone.now() + timedelta(days=7)
            lien = LienEvaluation.objects.create(
                palanquee=palanquee,
                token=uuid.uuid4(),
                date_expiration=expiration_date
            )
        else:
            from datetime import timedelta
            lien.date_expiration = timezone.now() + timedelta(days=7)
            lien.save()
        # Envoyer le mail
        ok, msg = envoyer_lien_evaluation(lien, request)
        if ok:
            nb_envoyes += 1
            # Ajouter le destinataire à la liste
            destinataires_envoyes.append({
                'nom': encadrant.nom,
                'prenom': encadrant.prenom,
                'email': encadrant.email,
                'palanquee': palanquee.nom
            })
        else:
            erreurs.append(f"{palanquee.nom} : {msg}")
    # Stocker la liste des destinataires dans la session pour l'affichage
    if destinataires_envoyes:
        request.session['destinataires_evaluation_envoyes'] = destinataires_envoyes
        # Stocker aussi dans la session pour l'export Excel
        request.session['destinataires_evaluation_export'] = {
            'destinataires': destinataires_envoyes,
            'seance_id': seance_id,
            'date_seance': seance.date.strftime('%d/%m/%Y'),
            'lieu': str(seance.lieu.nom) if seance.lieu else ''
        }
    if nb_envoyes:
        messages.success(request, f"{nb_envoyes} mails de lien d'évaluation envoyés aux encadrants.")
    if erreurs:
        messages.error(request, "Erreurs lors de l'envoi : " + ", ".join(erreurs))
    return redirect(_detail_route_name_for_seance(seance), pk=seance_id)

def _message_chemin_caci_copie(dest_path, nom_fichier):
    chemin_host = getattr(settings, 'CHEMIN_SFTP_HOST', None)
    if chemin_host:
        return f"Fichier CACI copié sur le serveur : {os.path.join(chemin_host, nom_fichier)}"
    return f"Fichier CACI copié : {dest_path}"

def copier_caci(request, adherent_id):
    adherent = get_object_or_404(Adherent, pk=adherent_id)
    caci = adherent.caci_fichier_effectif
    if not caci:
        messages.error(request, "Aucun fichier CACI à copier pour cet adhérent.")
        if request.GET.get('from') == 'dashboard':
            return redirect('dashboard')
        return redirect('adherent_list')
    chemin_sftp = getattr(settings, 'CHEMIN_SFTP', None)
    if not chemin_sftp:
        messages.error(request, "CHEMIN_SFTP non configuré. Définissez CHEMIN_SFTP dans le fichier .env.")
        if request.GET.get('from') == 'dashboard':
            return redirect('dashboard')
        return redirect('adherent_list')
    nom = adherent.nom.strip().replace(' ', '_')
    prenom = adherent.prenom.strip().replace(' ', '_')
    ext = os.path.splitext(caci.name)[1]
    date_caci = ''
    if adherent.date_delivrance_caci:
        date_caci = adherent.date_delivrance_caci.strftime('%Y-%m-%d')
    else:
        date_caci = 'sansdate'
    nouveau_nom = f"CACI_{nom}_{prenom}-{date_caci}{ext}"
    source_path = caci.path
    dest_path = os.path.join(chemin_sftp, nouveau_nom)
    try:
        shutil.copy2(source_path, dest_path)
        messages.success(request, _message_chemin_caci_copie(dest_path, nouveau_nom))
    except Exception as e:
        messages.error(request, f"Erreur lors de la copie : {e}")
    if request.GET.get('from') == 'dashboard':
        return redirect('dashboard')
    return redirect('adherent_list')

def copier_tous_caci(request):
    from .models import Adherent
    chemin_sftp = getattr(settings, 'CHEMIN_SFTP', None)
    if not chemin_sftp:
        messages.error(request, "CHEMIN_SFTP non configuré. Définissez CHEMIN_SFTP dans le fichier .env.")
        return redirect('adherent_list')
    adherents = Adherent.objects.filter(caci_fichier__isnull=False).exclude(caci_fichier='')
    nb_copies = 0
    erreurs = []
    for adherent in adherents:
        nom = adherent.nom.strip().replace(' ', '_')
        prenom = adherent.prenom.strip().replace(' ', '_')
        ext = os.path.splitext(adherent.caci_fichier.name)[1]
        date_caci = ''
        if adherent.date_delivrance_caci:
            date_caci = adherent.date_delivrance_caci.strftime('%Y-%m-%d')
        else:
            date_caci = 'sansdate'
        nouveau_nom = f"CACI_{nom}_{prenom}-{date_caci}{ext}"
        source_path = adherent.caci_fichier.path
        dest_path = os.path.join(chemin_sftp, nouveau_nom)
        try:
            shutil.copy2(source_path, dest_path)
            nb_copies += 1
        except Exception as e:
            erreurs.append(f"{adherent.nom} {adherent.prenom} : {e}")
    if nb_copies:
        chemin_host = getattr(settings, 'CHEMIN_SFTP_HOST', None)
        dossier_affichage = chemin_host or chemin_sftp
        messages.success(request, f"{nb_copies} fichier(s) CACI copié(s) dans {dossier_affichage}.")
    if erreurs:
        messages.error(request, "Erreurs : " + ", ".join(erreurs))
    return redirect('adherent_list')

def creer_compte_adherent(request, adherent_id):
    from gestion.models import Adherent
    from email.mime.image import MIMEImage

    adherent = Adherent.objects.get(pk=adherent_id)
    if adherent.user:
        messages.warning(request, "Un compte est déjà associé à cet adhérent.")
        return redirect('adherent_list')
    # Créer le User
    email = adherent.email
    username = email
    first_name = adherent.prenom
    last_name = adherent.nom
    # S'assurer que le username est unique
    UserModel = get_user_model()
    if UserModel.objects.filter(username=username).exists():
        messages.error(request, "Un utilisateur avec cet email existe déjà.")
        return redirect('adherent_list')
    user = UserModel.objects.create_user(
        username=username,
        email=email,
        first_name=first_name,
        last_name=last_name,
        is_active=True  # Compte activé dès la création
    )
    # Associer à l'adhérent
    adherent.user = user
    adherent.save()
    # Déterminer le groupe
    statut = adherent.statut
    if statut == 'eleve':
        group_name = 'eleve'
    elif statut == 'encadrant':
        group_name = 'encadrant'
    else:
        group_name = 'admin'
    group, created = Group.objects.get_or_create(name=group_name)
    user.groups.clear()
    user.groups.add(group)
    # Générer le lien d'activation
    current_site = get_current_site(request)
    subject = "Activation de votre compte Aquadémie Paris Plongée"
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = account_activation_token.make_token(user)
    activation_url = f"https://{current_site.domain}{reverse('password_reset_confirm', kwargs={'uidb64': uid, 'token': token})}"
    context = {
        'user': user,
        'activation_url': activation_url,
        'site_name': current_site.name,
        'domain': current_site.domain,
    }
    message_txt = render_to_string('registration/account_activation_email.txt', context)
    message_html = render_to_string('registration/account_activation_email.html', context)

    email_message = EmailMultiAlternatives(
        subject,
        message_txt,
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
    )
    email_message.attach_alternative(message_html, "text/html")

    # Signature inline
    signature_img_path = os.path.join(settings.BASE_DIR, 'static', 'Signature_mouss2.png')
    if os.path.exists(signature_img_path):
        with open(signature_img_path, 'rb') as img:
            mime_img = MIMEImage(img.read(), _subtype='png')
            mime_img.add_header('Content-ID', '<signature_mouss2>')
            mime_img.add_header('Content-Disposition', 'inline', filename='Signature_mouss2.png')
            email_message.attach(mime_img)

    # Procédure de création de compte en pièce jointe
    pdf_candidates = [
        os.path.join(settings.BASE_DIR, 'CREATION COMPTE APP.pdf'),
        os.path.join(settings.BASE_DIR, 'documents', 'CREATION COMPTE APP.pdf'),
        os.path.join(settings.BASE_DIR, 'static', 'CREATION COMPTE APP.pdf'),
    ]
    pdf_path = next((path for path in pdf_candidates if os.path.exists(path)), None)
    if pdf_path:
        with open(pdf_path, 'rb') as pdf_file:
            email_message.attach(
                'CREATION COMPTE APP.pdf',
                pdf_file.read(),
                'application/pdf',
            )
    else:
        messages.warning(
            request,
            "Compte créé et mail envoyé, mais la pièce jointe PDF est introuvable.",
        )

    email_message.send()
    messages.success(request, f"Compte utilisateur créé et mail d'activation envoyé à {user.email}.")
    return redirect('adherent_list')

@staff_member_required
def exporter_inscrits_seance_excel(request, seance_id):
    import openpyxl
    from openpyxl.utils import get_column_letter
    from openpyxl.styles import Alignment
    from django.http import HttpResponse
    from gestion.models import Seance, InscriptionSeance

    seance = get_object_or_404(Seance, pk=seance_id)
    inscriptions = seance.inscriptions.select_related('personne').all()

    # Séparation
    eleves = [i.personne for i in inscriptions if i.personne.statut == 'eleve']
    encadrants = [i.personne for i in inscriptions if i.personne.statut == 'encadrant']
    covoiturage = [i for i in inscriptions if i.covoiturage in ['propose', 'besoin']]

    # Colonnes communes
    colonnes = [
        'Nom Prénom', 'Date de naissance', 'Téléphone', 'Email', 'Adresse', 'CP', 'Ville',
        'Date de délivrance CACI', 'Numéro licence', 'Niveau', 'Statut', 'Adhérent'
    ]

    wb = openpyxl.Workbook()
    ws_eleves = wb.active
    ws_eleves.title = 'Élèves'
    ws_encadrants = wb.create_sheet('Encadrants')
    ws_covoit = wb.create_sheet('Covoiturage')

    # Helper pour remplir
    def ligne_adherent(a):
        return [
            f"{a.nom} {a.prenom}",
            a.date_naissance.strftime('%d/%m/%Y') if a.date_naissance else '',
            a.telephone,
            a.email,
            a.adresse,
            a.code_postal,
            a.ville,
            a.date_delivrance_caci.strftime('%d/%m/%Y') if a.date_delivrance_caci else '',
            a.numero_licence,
            a.get_niveau_display() if hasattr(a, 'get_niveau_display') else a.niveau,
            a.get_statut_display() if hasattr(a, 'get_statut_display') else a.statut,
            'Oui' if getattr(a, 'type_personne', 'adherent') == 'adherent' else 'Non',
        ]

    # Élèves
    ws_eleves.append(colonnes)
    for a in eleves:
        ws_eleves.append(ligne_adherent(a))

    # Encadrants
    ws_encadrants.append(colonnes)
    for a in encadrants:
        ws_encadrants.append(ligne_adherent(a))

    # Covoiturage
    colonnes_covoit = colonnes + ['Type covoiturage', 'Lieu covoiturage']
    ws_covoit.append(colonnes_covoit)
    for ins in covoiturage:
        a = ins.personne
        row = ligne_adherent(a)
        row += [dict(InscriptionSeance.COVOITURAGE_CHOICES).get(ins.covoiturage, ''), ins.lieu_covoiturage or '']
        ws_covoit.append(row)

    # Largeur colonnes
    for ws in [ws_eleves, ws_encadrants, ws_covoit]:
        for i, col in enumerate(ws.columns, 1):
            ws.column_dimensions[get_column_letter(i)].width = 18

    # Réponse HTTP
    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    nom_fichier = f"inscrits_seance_{seance.date.strftime('%Y-%m-%d')}.xlsx"
    response['Content-Disposition'] = f'attachment; filename="{nom_fichier}"'
    wb.save(response)
    return response


@login_required
@group_required('admin')
def exporter_participations_encadrants_excel(request):
    from openpyxl.styles import Font, PatternFill, Alignment

    seances = Seance.objects.all().order_by('date')
    date_debut = request.GET.get('date_debut')
    date_fin = request.GET.get('date_fin')

    if date_debut:
        seances = seances.filter(date__gte=date_debut)
    if date_fin:
        seances = seances.filter(date__lte=date_fin)

    seances = list(seances)
    seance_ids = [seance.id for seance in seances]

    participations_qs = InscriptionSeance.objects.filter(
        seance_id__in=seance_ids,
        personne__statut='encadrant',
        role_pour_seance='encadrant',
    ).values_list('personne_id', 'seance_id')
    participations = set(participations_qs)

    encadrants = (
        Adherent.objects.filter(
            statut='encadrant',
            inscriptions_seance__seance_id__in=seance_ids,
            inscriptions_seance__role_pour_seance='encadrant',
        )
        .distinct()
        .order_by('nom', 'prenom')
    )

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Participations encadrants'

    headers = ['Encadrant'] + [seance.date.strftime('%d/%m/%Y') for seance in seances]
    ws.append(headers)

    header_fill = PatternFill(start_color='D9E1F2', end_color='D9E1F2', fill_type='solid')
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.font = Font(bold=True)
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal='center', vertical='center')

    for encadrant in encadrants:
        row = [f"{encadrant.nom} {encadrant.prenom}"]
        for seance in seances:
            row.append('x' if (encadrant.id, seance.id) in participations else '')
        ws.append(row)

    ws.column_dimensions['A'].width = 35
    for col_idx in range(2, len(headers) + 1):
        col_letter = get_column_letter(col_idx)
        ws.column_dimensions[col_letter].width = 12

    for row in ws.iter_rows(min_row=2, min_col=2, max_row=ws.max_row, max_col=ws.max_column):
        for cell in row:
            cell.alignment = Alignment(horizontal='center', vertical='center')

    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    suffix = ''
    if date_debut or date_fin:
        suffix = f"_{date_debut or 'debut'}_{date_fin or 'fin'}"
    response['Content-Disposition'] = f'attachment; filename="participations_encadrants{suffix}.xlsx"'
    wb.save(response)
    return response

def affecter_section_masse(request):
    from django.contrib import messages
    from django.shortcuts import redirect
    # On propose tous les adhérents (club ou non), statut élève, sans section
    adherents_sans_section = Adherent.objects.filter(statut='eleve').filter(sections=None)
    if request.method == 'POST':
        form = AffectationSectionMasseForm(request.POST, adherents_queryset=adherents_sans_section)
        if form.is_valid():
            section = form.cleaned_data['section']
            adherents = form.cleaned_data['adherents']
            for adherent in adherents:
                adherent.sections.add(section)
            messages.success(request, f"Section '{section}' affectée à {adherents.count()} adhérent(s).")
            return redirect('adherent_list')
    else:
        form = AffectationSectionMasseForm(adherents_queryset=adherents_sans_section)
    return render(request, 'gestion/affecter_section_masse.html', {'form': form, 'adherents': adherents_sans_section})


@login_required
def gestion_licences(request):
    """Écran de gestion des statuts de licence (admin / codir)."""
    if not can_access_dashboard(request.user):
        return redirect('login')

    qs = Adherent.objects.filter(actif=True).order_by('nom', 'prenom')
    context = {
        'licences_a_valider': qs.filter(statut_licence='a_valider'),
        'licences_valides': qs.filter(statut_licence='valide'),
        'licences_externes': qs.filter(statut_licence='externe'),
        'statut_licence_choices': Adherent.STATUT_LICENCE_CHOICES,
    }
    return render(request, 'gestion/gestion_licences.html', context)


@login_required
@require_POST
def api_update_statut_licence(request, adherent_id):
    """AJAX : met à jour le statut de licence d'un adhérent actif."""
    if not can_access_dashboard(request.user):
        return JsonResponse({'success': False, 'error': 'Permission refusée'}, status=403)

    adherent = get_object_or_404(Adherent, pk=adherent_id, actif=True)
    try:
        payload = json.loads(request.body.decode('utf-8') or '{}')
    except json.JSONDecodeError:
        payload = {}
    nouveau_statut = payload.get('statut_licence') or request.POST.get('statut_licence')
    valeurs_valides = {choice[0] for choice in Adherent.STATUT_LICENCE_CHOICES}
    if nouveau_statut not in valeurs_valides:
        return JsonResponse({'success': False, 'error': 'Statut de licence invalide'}, status=400)

    adherent.statut_licence = nouveau_statut
    adherent.save(update_fields=['statut_licence', 'date_modification'])
    return JsonResponse({
        'success': True,
        'adherent_id': adherent.id,
        'statut_licence': adherent.statut_licence,
        'statut_licence_display': adherent.get_statut_licence_display(),
    })


@login_required
def export_licences_excel(request):
    """Export Excel des adhérents/non-adhérents actifs avec statut de licence."""
    if not can_access_dashboard(request.user):
        return redirect('login')

    import pandas as pd

    qs = Adherent.objects.filter(actif=True).order_by('statut_licence', 'nom', 'prenom')
    colonnes = [
        'Nom', 'Prénom', 'Niveau', 'Statut', 'Numéro de licence', 'Date délivrance CACI',
        'Statut licence', 'Type de personne', 'Email', 'Téléphone',
    ]

    def row(a):
        return {
            'Nom': a.nom.upper(),
            'Prénom': a.prenom.capitalize(),
            'Niveau': a.get_niveau_display(),
            'Statut': a.get_statut_display(),
            'Numéro de licence': a.numero_licence or '',
            'Date délivrance CACI': a.date_delivrance_caci,
            'Statut licence': a.get_statut_licence_display(),
            'Type de personne': a.get_type_personne_display(),
            'Email': a.email,
            'Téléphone': a.telephone,
        }

    data_a_valider = [row(a) for a in qs.filter(statut_licence='a_valider')]
    data_valides = [row(a) for a in qs.filter(statut_licence='valide')]
    data_externes = [row(a) for a in qs.filter(statut_licence='externe')]

    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = 'attachment; filename="gestion_licences.xlsx"'
    with pd.ExcelWriter(response, engine='openpyxl') as writer:
        pd.DataFrame(data_a_valider, columns=colonnes).to_excel(
            writer, sheet_name='Licences à valider', index=False
        )
        pd.DataFrame(data_valides, columns=colonnes).to_excel(
            writer, sheet_name='Licences valides', index=False
        )
        pd.DataFrame(data_externes, columns=colonnes).to_excel(
            writer, sheet_name='Licences externes', index=False
        )
    return response


@login_required
@group_required('admin')
def evaluations_list(request):
    from gestion.models import Palanquee, EvaluationExercice, Adherent
    palanquees_evaluees_ids = (
        EvaluationExercice.objects.values_list('palanquee_id', flat=True).distinct()
    )
    palanquees = Palanquee.objects.filter(id__in=palanquees_evaluees_ids, encadrant__isnull=False)

    # Filtres
    date_seance = request.GET.get('date_seance')
    encadrant_id = request.GET.get('encadrant')
    eleve_id = request.GET.get('eleve')
    if date_seance:
        palanquees = palanquees.filter(seance__date=date_seance)
    if encadrant_id:
        palanquees = palanquees.filter(encadrant_id=encadrant_id)
    if eleve_id:
        palanquees = palanquees.filter(eleves__id=eleve_id)
    palanquees = palanquees.select_related('seance', 'encadrant').prefetch_related('eleves').order_by('-seance__date', 'encadrant__nom').distinct()

    # Pour les filtres dropdown
    encadrants = Adherent.objects.filter(statut='encadrant').order_by('nom', 'prenom')
    eleves = Adherent.objects.filter(statut='eleve').order_by('nom', 'prenom')
    dates = Palanquee.objects.filter(id__in=palanquees_evaluees_ids).values_list('seance__date', flat=True).distinct().order_by('-seance__date')

    context = {
        'palanquees': palanquees,
        'encadrants': encadrants,
        'eleves': eleves,
        'dates': dates,
    }
    return render(request, 'gestion/evaluations_list.html', context)


@login_required
@group_required('admin')
def sortie_evaluations(request, seance_id):
    seance = get_object_or_404(Seance, pk=seance_id, type=Seance.TYPE_SORTIE)
    palanquees = (
        seance.palanques.select_related('encadrant')
        .prefetch_related('eleves', 'evaluations_exercices')
        .order_by('nom')
    )
    palanquees_data = []
    for palanquee in palanquees:
        evaluations = EvaluationExercice.objects.filter(palanquee=palanquee)
        if not evaluations.exists():
            continue
        palanquees_data.append(
            {
                'palanquee': palanquee,
                'nb_evaluations': evaluations.count(),
                'nb_eleves_evalues': evaluations.values('eleve_id').distinct().count(),
                'derniere_evaluation': evaluations.order_by('-date_evaluation').first(),
            }
        )

    context = {
        'seance': seance,
        'palanquees_data': palanquees_data,
    }
    return render(request, 'gestion/sortie_evaluations.html', context)


def _get_sortie_source_pour_duplication(request, sortie_cible):
    sortie_source_id = request.POST.get('sortie_source_id')
    if not sortie_source_id:
        messages.error(request, "Veuillez sélectionner une sortie source.")
        return None

    try:
        sortie_source_id = int(sortie_source_id)
    except (TypeError, ValueError):
        messages.error(request, "La sortie source sélectionnée est invalide.")
        return None

    if sortie_source_id == sortie_cible.pk:
        messages.error(request, "La sortie source doit être différente de la sortie cible.")
        return None

    return get_object_or_404(Seance, pk=sortie_source_id, type=Seance.TYPE_SORTIE)


def _dupliquer_inscriptions_depuis_sortie(sortie_cible, sortie_source):
    inscriptions_source = sortie_source.inscriptions.select_related('personne').all()
    nb_creees = 0
    nb_mises_a_jour = 0
    for inscription_source in inscriptions_source:
        inscription_cible, created = InscriptionSeance.objects.get_or_create(
            seance=sortie_cible,
            personne=inscription_source.personne,
            defaults={
                'covoiturage': inscription_source.covoiturage,
                'lieu_covoiturage': inscription_source.lieu_covoiturage,
                'role_pour_seance': inscription_source.role_pour_seance,
            },
        )
        if created:
            nb_creees += 1
        else:
            inscription_cible.covoiturage = inscription_source.covoiturage
            inscription_cible.lieu_covoiturage = inscription_source.lieu_covoiturage
            inscription_cible.role_pour_seance = inscription_source.role_pour_seance
            inscription_cible.save(update_fields=['covoiturage', 'lieu_covoiturage', 'role_pour_seance'])
            nb_mises_a_jour += 1
    return nb_creees, nb_mises_a_jour


def _dupliquer_palanquees_depuis_sortie(sortie_cible, sortie_source, avec_exercices=False):
    sortie_cible.palanques.all().delete()
    inscrits_ids = set(sortie_cible.inscriptions.values_list('personne_id', flat=True))
    palanquees_source = sortie_source.palanques.prefetch_related(
        'competences', 'exercices_prevus', 'palanqueeeleve_set'
    ).order_by('id')
    nb_palanquees = 0
    for pal_source in palanquees_source:
        pal_cible = Palanquee.objects.create(
            nom=pal_source.nom,
            seance=sortie_cible,
            section=pal_source.section,
            encadrant=pal_source.encadrant,
            precision_exercices=pal_source.precision_exercices,
            duree=pal_source.duree,
            profondeur_max=pal_source.profondeur_max,
        )
        pal_cible.competences.set(pal_source.competences.all())
        if avec_exercices:
            pal_cible.exercices_prevus.set(pal_source.exercices_prevus_pour_seance())
        for pal_eleve in pal_source.palanqueeeleve_set.all():
            if pal_eleve.eleve_id in inscrits_ids:
                PalanqueeEleve.objects.create(
                    palanquee=pal_cible,
                    eleve_id=pal_eleve.eleve_id,
                    aptitude=pal_eleve.aptitude,
                )
        nb_palanquees += 1
    return nb_palanquees


@login_required
@group_required('admin')
@require_POST
def dupliquer_inscrits_sortie(request, seance_id):
    sortie_cible = get_object_or_404(Seance, pk=seance_id, type=Seance.TYPE_SORTIE)
    sortie_source = _get_sortie_source_pour_duplication(request, sortie_cible)
    if not sortie_source:
        return redirect('sortie_detail', pk=sortie_cible.pk)

    nb_creees, nb_mises_a_jour = _dupliquer_inscriptions_depuis_sortie(sortie_cible, sortie_source)
    messages.success(
        request,
        f"Duplications terminées depuis la sortie du {sortie_source.date.strftime('%d/%m/%Y')} : "
        f"{nb_creees} inscription(s) créée(s), {nb_mises_a_jour} mise(s) à jour.",
    )
    return redirect('sortie_detail', pk=sortie_cible.pk)


@login_required
@group_required('admin')
@require_POST
def dupliquer_inscrits_palanquees_sortie(request, seance_id):
    from django.db import transaction

    sortie_cible = get_object_or_404(Seance, pk=seance_id, type=Seance.TYPE_SORTIE)
    sortie_source = _get_sortie_source_pour_duplication(request, sortie_cible)
    if not sortie_source:
        return redirect('sortie_detail', pk=sortie_cible.pk)

    avec_exercices = request.POST.get('avec_exercices') == '1'
    with transaction.atomic():
        nb_creees, nb_mises_a_jour = _dupliquer_inscriptions_depuis_sortie(sortie_cible, sortie_source)
        nb_palanquees = _dupliquer_palanquees_depuis_sortie(sortie_cible, sortie_source, avec_exercices=avec_exercices)

    exercices_label = "avec" if avec_exercices else "sans"
    messages.success(
        request,
        f"Recopie terminée depuis la sortie du {sortie_source.date.strftime('%d/%m/%Y')} : "
        f"{nb_creees} inscription(s) créée(s), {nb_mises_a_jour} mise(s) à jour, "
        f"{nb_palanquees} palanquée(s) recréée(s) ({exercices_label} exercices).",
    )
    return redirect('sortie_detail', pk=sortie_cible.pk)

@require_GET
@staff_member_required
def api_modele_mail(request, modele_id):
    modele = get_object_or_404(ModeleMailSeance, pk=modele_id)
    return JsonResponse({
        'objet': modele.objet,
        'contenu': modele.contenu,
    })


@login_required
def supprimer_modele_mail_adherents(request, modele_id):
    if not peut_consulter_adherents(request.user):
        return redirect('login')
    modele = modeles_mail_adherents_visibles(request.user).filter(pk=modele_id).first()
    if modele is None:
        messages.error(request, "Modèle introuvable.")
    else:
        modele.delete()
        messages.success(request, "Modèle supprimé avec succès.")
    return redirect(request.META.get('HTTP_REFERER', 'adherents_communiquer'))

@staff_member_required
def supprimer_modele_mail(request, modele_id):
    modele = get_object_or_404(ModeleMailSeance, pk=modele_id)
    modele.delete()
    from django.contrib import messages
    messages.success(request, "Modèle supprimé avec succès.")
    return redirect(request.META.get('HTTP_REFERER', 'seance_list'))

@staff_member_required
def envoyer_pdf_palanquee_encadrant(request, palanquee_id):
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4
    from io import BytesIO
    import os
    from django.conf import settings
    from .utils import get_signature_html
    from django.core.mail import EmailMultiAlternatives
    from django.template.loader import render_to_string
    from .models import Palanquee

    palanquee = get_object_or_404(Palanquee, pk=palanquee_id)
    encadrant = palanquee.encadrant
    seance = palanquee.seance
    detail_route_name = _detail_route_name_for_seance(seance)
    if not encadrant or not encadrant.email:
        messages.error(request, "Aucun encadrant ou email pour cette palanquée.")
        return redirect(detail_route_name, pk=seance.pk)
    # Générer le PDF en mémoire
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4)
    elements = []
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        'CustomTitle', parent=styles['Heading1'], fontSize=16, spaceAfter=30, alignment=TA_CENTER
    )
    heading_style = ParagraphStyle(
        'CustomHeading', parent=styles['Heading2'], fontSize=14, spaceAfter=12, spaceBefore=20
    )
    normal_style = styles['Normal']
    encadrant_nom = palanquee.encadrant.nom_complet if palanquee.encadrant else "-"
    elements.append(Paragraph(f"Palanquée : {encadrant_nom}", title_style))
    elements.append(Spacer(1, 20))
    elements.append(Paragraph("Informations générales", heading_style))
    elements.append(Paragraph(f"<b>Date :</b> {palanquee.seance.date.strftime('%d/%m/%Y')}", normal_style))
    elements.append(Paragraph(f"<b>Lieu :</b> {palanquee.seance.lieu}", normal_style))
    elements.append(Paragraph(f"<b>Encadrant :</b> {encadrant_nom}", normal_style))
    elements.append(Paragraph(f"<b>Section :</b> {palanquee.section.get_nom_display()}", normal_style))
    elements.append(Spacer(1, 12))
    elements.append(Paragraph("Élèves", heading_style))
    eleves_list = [eleve.nom_complet for eleve in palanquee.eleves.all()]
    elements.append(Paragraph(f"<b>Participants :</b> {', '.join(eleves_list)}", normal_style))
    elements.append(Spacer(1, 12))
    elements.append(Paragraph("Exercices prévus", heading_style))
    exercices_list = [ex.nom for ex in palanquee.exercices_prevus_pour_seance()]
    for i, exercice in enumerate(exercices_list, 1):
        elements.append(Paragraph(f"{i}. {exercice}", normal_style))
    elements.append(Spacer(1, 12))
    if palanquee.precision_exercices:
        elements.append(Paragraph("Nota", heading_style))
        elements.append(Paragraph(palanquee.precision_exercices, normal_style))
    doc.build(elements)
    buffer.seek(0)
    # Préparer et envoyer le mail
    signature_html = get_signature_html()
    signature_img_path = os.path.join(settings.BASE_DIR, 'static', 'Signature_mouss.png')
    subject = f"Fiche palanquée - {palanquee.nom} ({seance.date})"
    body = render_to_string('gestion/email_pdf_palanquee.txt', {'palanquee': palanquee, 'seance': seance})
    body_html = f"<p>{body.replace(chr(10), '<br>')}</p>{signature_html}"
    email = EmailMultiAlternatives(subject, body, to=[encadrant.email])
    email.attach(f"fiche_palanquee_{palanquee.seance.date}_{palanquee.encadrant.nom_complet}.pdf", buffer.read(), 'application/pdf')
    email.attach_alternative(body_html, "text/html")
    if os.path.exists(signature_img_path):
        with open(signature_img_path, 'rb') as img:
            mime_img = MIMEImage(img.read(), _subtype='png')
            mime_img.add_header('Content-ID', '<signature_mouss2>')
            mime_img.add_header('Content-Disposition', 'inline', filename='Signature_mouss2.png')
            email.attach(mime_img)
    try:
        email.send()
        messages.success(request, f"PDF envoyé à l'encadrant {encadrant.nom_complet}.")
    except Exception as e:
        messages.error(request, f"Erreur lors de l'envoi : {str(e)}")
    return redirect(detail_route_name, pk=seance.pk)

#@method_decorator(staff_member_required, name='dispatch')
class CommunicationAdherentsView(LoginRequiredMixin, View):
    def get(self, request):
        # Vérifier les permissions d'accès
        if not peut_consulter_adherents(request.user):
            return redirect('login')
        adherents_qs = Adherent.objects.filter(actif=True).select_related('user').prefetch_related('user__groups').order_by('nom', 'prenom')
        if est_voyage_seul(request.user):
            adherents_qs = adherents_qs.filter(type_personne='adherent')
        # Préparer les données pour identifier les membres codir
        adherents_avec_codir = []
        for adherent in adherents_qs:
            is_codir = False
            if adherent.user:
                is_codir = adherent.user.groups.filter(name='codir').exists()
            adherents_avec_codir.append((adherent, is_codir))
        
        adherents_choices = [
            (str(a.id), f"{a.nom.upper()} {a.prenom.capitalize()} ({a.email})")
            for a in adherents_qs
        ]
        listes_diffusion = listes_diffusion_visibles(request.user)
        form = CommunicationAdherentsForm(
            inscrits_choices=adherents_choices,
            listes_diffusion=listes_diffusion,
            utilisateur=request.user,
        )
        modeles = modeles_mail_adherents_visibles(request.user)
        historique = HistoriqueMailAdherents.objects.order_by('-date_envoi')[:20]
        # Préparer les données des listes pour le JavaScript (IDs des adhérents par liste)
        import json
        listes_data = {}
        for liste in listes_diffusion:
            listes_data[liste.id] = list(liste.adherents.filter(actif=True).values_list('id', flat=True))
        # Récupérer la liste des destinataires depuis la session (si disponible)
        destinataires_envoyes = None
        if 'destinataires_adherents_envoyes' in request.session:
            destinataires_envoyes = request.session.pop('destinataires_adherents_envoyes')
        return render(request, 'gestion/communication_adherents.html', {
            'form': form,
            'adherents': adherents_qs,
            'adherents_avec_codir': adherents_avec_codir,
            'modeles': modeles,
            'historique': historique,
            'listes_diffusion': listes_diffusion,
            'listes_data': json.dumps(listes_data),
            'destinataires_envoyes': destinataires_envoyes,
        })

    def post(self, request):
        if not peut_consulter_adherents(request.user):
            return redirect('login')
        from .models import ListeDiffusion
        adherents_qs = Adherent.objects.filter(actif=True).select_related('user').prefetch_related('user__groups').order_by('nom', 'prenom')
        if est_voyage_seul(request.user):
            adherents_qs = adherents_qs.filter(type_personne='adherent')
        # Préparer les données pour identifier les membres codir
        adherents_avec_codir = []
        for adherent in adherents_qs:
            is_codir = False
            if adherent.user:
                is_codir = adherent.user.groups.filter(name='codir').exists()
            adherents_avec_codir.append((adherent, is_codir))
        
        adherents_choices = [
            (str(a.id), f"{a.nom.upper()} {a.prenom.capitalize()} ({a.email})")
            for a in adherents_qs
        ]
        listes_diffusion = listes_diffusion_visibles(request.user)
        form = CommunicationAdherentsForm(
            request.POST,
            request.FILES,
            inscrits_choices=adherents_choices,
            listes_diffusion=listes_diffusion,
            utilisateur=request.user,
        )
        modeles = modeles_mail_adherents_visibles(request.user)
        historique = HistoriqueMailAdherents.objects.all()[:20]
        # Préparer les données des listes pour le JavaScript (IDs des adhérents par liste)
        import json
        listes_data = {}
        for liste in listes_diffusion:
            listes_data[liste.id] = list(liste.adherents.filter(actif=True).values_list('id', flat=True))

        # Suppression d'un modèle
        if 'supprimer_modele' in request.POST:
            modele_id = request.POST.get('modele')
            if modele_id:
                supprime, _ = modeles.filter(id=modele_id).delete()
                if supprime:
                    messages.success(request, "Modèle supprimé avec succès.")
                else:
                    messages.error(request, "Modèle introuvable.")
                return redirect('adherents_communiquer')

        # Enregistrement d'un modèle
        if 'enregistrer_modele' in request.POST:
            nom = request.POST.get('nom_modele', '').strip()
            objet = request.POST.get('objet', '').strip()
            contenu = request.POST.get('contenu', '').strip()
            if nom:
                from django.db import IntegrityError
                try:
                    ModeleMailAdherents.objects.create(
                        nom=nom,
                        objet=objet,
                        contenu=contenu,
                        auteur=request.user
                    )
                except IntegrityError:
                    messages.error(request, "Vous avez déjà un modèle portant ce nom.")
                    return render(request, 'gestion/communication_adherents.html', {
                        'form': form,
                        'adherents': adherents_qs,
                        'adherents_avec_codir': adherents_avec_codir,
                        'modeles': modeles,
                        'historique': historique,
                        'listes_diffusion': listes_diffusion,
                        'listes_data': json.dumps(listes_data),
                    })
                messages.success(request, "Modèle enregistré avec succès.")
                return redirect('adherents_communiquer')
            else:
                messages.error(request, "Veuillez donner un nom au modèle.")
                return render(request, 'gestion/communication_adherents.html', {
                    'form': form,
                    'adherents': adherents_qs,
                    'adherents_avec_codir': adherents_avec_codir,
                    'modeles': modeles,
                    'historique': historique,
                    'listes_diffusion': listes_diffusion,
                    'listes_data': json.dumps(listes_data),
                })

        # Création d'une liste de diffusion
        if 'creer_liste_diffusion' in request.POST:
            nom_liste = request.POST.get('nom_liste', '').strip()
            ids_adherents = request.POST.getlist('adherents_liste')
            if nom_liste and ids_adherents:
                from django.db import IntegrityError
                try:
                    liste = ListeDiffusion.objects.create(nom=nom_liste, auteur=request.user)
                except IntegrityError:
                    messages.error(request, "Vous avez déjà une liste de diffusion portant ce nom.")
                    return render(request, 'gestion/communication_adherents.html', {
                        'form': form,
                        'adherents': adherents_qs,
                        'adherents_avec_codir': adherents_avec_codir,
                        'modeles': modeles,
                        'historique': historique,
                        'listes_diffusion': listes_diffusion,
                        'listes_data': json.dumps(listes_data),
                    })
                liste.adherents.set(Adherent.objects.filter(id__in=ids_adherents))
                messages.success(request, f"Liste de diffusion '{nom_liste}' créée avec succès.")
                return redirect('adherents_communiquer')
            else:
                messages.error(request, "Veuillez donner un nom à la liste et sélectionner au moins un adhérent.")
                return render(request, 'gestion/communication_adherents.html', {
                    'form': form,
                    'adherents': adherents_qs,
                    'adherents_avec_codir': adherents_avec_codir,
                    'modeles': modeles,
                    'historique': historique,
                    'listes_diffusion': listes_diffusion,
                    'listes_data': json.dumps(listes_data),
                })

        # Envoi du mail
        if form.is_valid():
            destinataires = []
            ids = form.cleaned_data['inscrits_choisis']
            destinataires_choix = form.cleaned_data['destinataires']
            
            # Si une liste personnalisée est sélectionnée, on utilise quand même les adhérents cochés
            # (la liste sert juste à pré-remplir les cases, mais l'utilisateur peut modifier)
            # Sinon, utiliser la logique existante
            if destinataires_choix == 'aucun' and len(ids) == 0:
                messages.error(request, "Aucun destinataire sélectionné.")
                return render(request, 'gestion/communication_adherents.html', {
                    'form': form,
                    'adherents': adherents_qs,
                    'adherents_avec_codir': adherents_avec_codir,
                    'modeles': modeles,
                    'historique': historique,
                    'listes_diffusion': listes_diffusion,
                    'listes_data': json.dumps(listes_data),
                })
            else:
                destinataires = list(adherents_qs.filter(id__in=ids).values_list('email', flat=True))
            destinataires = [email.strip() for email in destinataires if email and email.strip()]
            destinataires = list(set(destinataires))
            if not destinataires:
                messages.error(request, "Aucun destinataire sélectionné.")
                return render(request, 'gestion/communication_adherents.html', {
                    'form': form,
                    'adherents': adherents_qs,
                    'adherents_avec_codir': adherents_avec_codir,
                    'modeles': modeles,
                    'historique': historique,
                    'listes_diffusion': listes_diffusion,
                    'listes_data': json.dumps(listes_data),
                })
            fichiers = request.FILES.getlist('fichiers')
            if len(fichiers) > 5:
                messages.error(request, "Vous ne pouvez joindre que 5 fichiers maximum.")
                return render(request, 'gestion/communication_adherents.html', {
                    'form': form,
                    'adherents': adherents_qs,
                    'adherents_avec_codir': adherents_avec_codir,
                    'modeles': modeles,
                    'historique': historique,
                    'listes_diffusion': listes_diffusion,
                    'listes_data': json.dumps(listes_data),
                })
            for f in fichiers:
                if f.size > 5*1024*1024:
                    messages.error(request, f"Le fichier {f.name} dépasse la taille maximale de 5Mo.")
                    return render(request, 'gestion/communication_adherents.html', {
                        'form': form,
                        'adherents': adherents_qs,
                        'adherents_avec_codir': adherents_avec_codir,
                        'modeles': modeles,
                        'historique': historique,
                        'listes_diffusion': listes_diffusion,
                    })
            from django.core.mail import EmailMessage
            from django.conf import settings
            # Charger les fichiers en mémoire une seule fois pour éviter les problèmes de lecture multiple
            fichiers_data = []
            for f in fichiers:
                f.seek(0)  # S'assurer que le pointeur est au début
                fichiers_data.append({
                    'name': f.name,
                    'content': f.read(),
                    'content_type': f.content_type
                })
            
            # Déterminer le reply-to
            default_reply = getattr(settings, 'DEFAULT_FROM_EMAIL', None)
            reply_to_list = []
            if default_reply:
                reply_to_list.append(default_reply)
            if request.user and getattr(request.user, 'email', ''):
                user_email = request.user.email.strip()
                if user_email and user_email.lower() not in [addr.lower() for addr in reply_to_list]:
                    reply_to_list.append(user_email)

            # Récupérer les informations complètes des destinataires (nom, prénom, email)
            destinataires_complets = []
            for email in destinataires:
                adherent = adherents_qs.filter(email=email).first()
                if adherent:
                    destinataires_complets.append({
                        'nom': adherent.nom,
                        'prenom': adherent.prenom,
                        'email': adherent.email
                    })
            
            # Envoi individuel à chaque destinataire (sans BCC)
            batch_size = 10
            destinataires_envoyes = []
            for i in range(0, len(destinataires), batch_size):
                batch = destinataires[i:i+batch_size]
                # Envoyer un mail individuel à chaque destinataire du lot
                for email_dest in batch:
                    email = EmailMessage(
                        subject=form.cleaned_data['objet'],
                        body=form.cleaned_data['contenu'],
                        from_email=settings.DEFAULT_FROM_EMAIL,
                        to=[email_dest],
                        reply_to=reply_to_list if reply_to_list else None,
                    )
                    email.content_subtype = "html"
                    # Utiliser les données pré-chargées au lieu de relire les fichiers
                    for f_data in fichiers_data:
                        email.attach(f_data['name'], f_data['content'], f_data['content_type'])
                    email.send()
                    # Ajouter le destinataire à la liste
                    dest_info = next((d for d in destinataires_complets if d['email'] == email_dest), None)
                    if dest_info and dest_info not in destinataires_envoyes:
                        destinataires_envoyes.append(dest_info)
                # Pause entre les lots pour éviter les limites SMTP
                if (i + batch_size) < len(destinataires):
                    time.sleep(3)
            
            # Stocker la liste des destinataires dans la session pour l'affichage
            if destinataires_envoyes:
                request.session['destinataires_adherents_envoyes'] = destinataires_envoyes
                # Stocker aussi dans la session pour l'export Excel
                request.session['destinataires_adherents_export'] = {
                    'destinataires': destinataires_envoyes,
                    'objet': form.cleaned_data['objet']
                }
            
            # Historique
            HistoriqueMailAdherents.objects.create(
                objet=form.cleaned_data['objet'],
                contenu=form.cleaned_data['contenu'],
                destinataires=",".join(destinataires),
                fichiers=",".join([f.name for f in fichiers]),
                auteur=request.user
            )
            messages.success(request, f"Mail envoyé avec succès à {len(destinataires_envoyes)} destinataire(s).")
            return redirect('adherents_communiquer')
        else:
            return render(request, 'gestion/communication_adherents.html', {
                'form': form,
                'adherents': adherents_qs,
                'adherents_avec_codir': adherents_avec_codir,
                'modeles': modeles,
                'historique': historique,
                'listes_diffusion': listes_diffusion,
                'listes_data': json.dumps(listes_data),
            })

@require_GET
@login_required
def api_modele_mail_adherents(request, modele_id):
    if not peut_consulter_adherents(request.user):
        return JsonResponse({'error': 'Accès refusé'}, status=403)
    modele = modeles_mail_adherents_visibles(request.user).filter(id=modele_id).first()
    if not modele:
        return JsonResponse({'error': 'Modèle introuvable'}, status=404)
    return JsonResponse({
        'objet': modele.objet,
        'contenu': modele.contenu,
    })

@login_required
def supprimer_liste_diffusion(request, liste_id):
    if not peut_consulter_adherents(request.user):
        return redirect('login')
    liste = listes_diffusion_visibles(request.user).filter(pk=liste_id).first()
    if liste is None:
        messages.error(request, "Liste de diffusion introuvable.")
    elif request.method == 'POST':
        nom_liste = liste.nom
        liste.delete()
        messages.success(request, f"Liste de diffusion '{nom_liste}' supprimée avec succès.")
    return redirect('adherents_communiquer')

@require_POST
def adherent_desactiver(request, pk):
    adherent = get_object_or_404(Adherent, pk=pk)
    adherent.actif = False
    adherent.save()
    return redirect('adherent_list')

@require_POST
@login_required
def supprimer_historique_mail_adherents(request, mail_id):
    if not peut_consulter_adherents(request.user):
        return redirect('login')
    HistoriqueMailAdherents.objects.filter(id=mail_id).delete()
    messages.success(request, "Entrée d'historique supprimée.")
    return redirect('adherents_communiquer')

@login_required
def suivi_inscrits_seance(request, seance_id):
    """Vue principale pour le suivi des inscrits par section"""
    seance = get_object_or_404(Seance, pk=seance_id)
    sections = Section.objects.all().order_by('nom')
    
    context = {
        'seance': seance,
        'sections': sections,
    }
    return render(request, 'gestion/seance_suivi_inscrits.html', context)

@login_required
def api_suivi_inscrits_section(request, seance_id):
    """API AJAX pour charger les exercices et les données des élèves selon la section"""
    from django.db.models import Max, Count
    
    seance = get_object_or_404(Seance, pk=seance_id)
    section_id = request.GET.get('section_id')
    
    if not section_id:
        return JsonResponse({'error': 'section_id requis'}, status=400)
    
    try:
        section = Section.objects.get(pk=section_id)
    except Section.DoesNotExist:
        return JsonResponse({'error': 'Section introuvable'}, status=404)
    
    # Récupérer les exercices de la section (via les compétences)
    competences = Competence.objects.filter(section=section).prefetch_related('exercices')
    exercices_ids = set()
    for comp in competences:
        exercices_ids.update(comp.exercices.filter(type=Exercice.TYPE_CLASSIQUE).values_list('id', flat=True))
    
    exercices = Exercice.objects.filter(id__in=exercices_ids).order_by('nom')
    
    # Récupérer les élèves inscrits à la séance ET de la section
    inscriptions = InscriptionSeance.objects.filter(
        seance=seance,
        personne__statut='eleve',
        personne__sections=section
    ).select_related('personne')
    
    eleves = [ins.personne for ins in inscriptions]
    
    # Pour chaque exercice, préparer les données des élèves
    result = {
        'section_nom': section.get_nom_display(),
        'exercices': [],
        'eleves': []
    }
    
    for exercice in exercices:
        exercice_data = {
            'id': exercice.id,
            'nom': exercice.nom,
            'eleves_data': []
        }
        
        for eleve in eleves:
            # Récupérer toutes les évaluations de cet élève pour cet exercice (toutes séances confondues)
            evaluations = EvaluationExercice.objects.filter(
                eleve=eleve,
                exercice=exercice
            ).select_related('encadrant', 'palanquee__seance').order_by('-date_evaluation')
            
            # Trouver la note maximale
            note_max = None
            if evaluations.exists():
                note_max = evaluations.aggregate(Max('note'))['note__max']
            
            # Compter le nombre d'évaluations avec cette note maximale
            nb_eval_max = 0
            derniere_eval_max = None
            if note_max:
                evals_max = evaluations.filter(note=note_max).order_by('-date_evaluation')
                nb_eval_max = evals_max.count()
                # Dernière évaluation avec la note maximale
                derniere_eval_max = evals_max.first()
            
            # Dernière évaluation (toutes notes confondues)
            derniere_eval = evaluations.first()
            
            # Préparer toutes les évaluations pour l'affichage par élève (ordonnées par note décroissante)
            toutes_evaluations = []
            for eval in evaluations:
                if eval.note:  # Seulement les évaluations avec une note
                    toutes_evaluations.append({
                        'note': eval.note,
                        'date': eval.date_evaluation.strftime('%d/%m/%Y') if eval.date_evaluation else '',
                        'commentaire': eval.commentaire or '',
                        'encadrant': eval.encadrant.nom_complet if eval.encadrant else ''
                    })
            # Trier par note décroissante
            toutes_evaluations.sort(key=lambda x: x['note'], reverse=True)
            
            eleve_data = {
                'id': eleve.id,
                'nom': eleve.nom,
                'prenom': eleve.prenom,
                'nom_complet': eleve.nom_complet,
                'note_max': note_max,
                'nb_eval_max': nb_eval_max,
                'commentaire': derniere_eval.commentaire if derniere_eval else '',
                'date_derniere_eval': derniere_eval.date_evaluation.strftime('%d/%m/%Y') if derniere_eval and derniere_eval.date_evaluation else '',
                'date_seance': derniere_eval.palanquee.seance.date.strftime('%d/%m/%Y') if derniere_eval and derniere_eval.palanquee and derniere_eval.palanquee.seance else '',
                'encadrant_max': derniere_eval_max.encadrant.nom_complet if derniere_eval_max and derniere_eval_max.encadrant else '',
                'has_evaluation': evaluations.exists(),
                'toutes_evaluations': toutes_evaluations  # Pour l'affichage par élève
            }
            
            exercice_data['eleves_data'].append(eleve_data)
        
        result['exercices'].append(exercice_data)
    
    # Liste des élèves pour référence
    result['eleves'] = [
        {'id': e.id, 'nom': e.nom, 'prenom': e.prenom, 'nom_complet': e.nom_complet}
        for e in eleves
    ]
    
    # Structure pour l'affichage par élève
    result['eleves_data'] = []
    for eleve in eleves:
        eleve_data = {
            'id': eleve.id,
            'nom': eleve.nom,
            'prenom': eleve.prenom,
            'nom_complet': eleve.nom_complet,
            'exercices': []
        }
        
        for exercice in exercices:
            # Récupérer toutes les évaluations de cet élève pour cet exercice
            evaluations = EvaluationExercice.objects.filter(
                eleve=eleve,
                exercice=exercice
            ).select_related('encadrant', 'palanquee__seance').order_by('-date_evaluation')
            
            # Trouver la note maximale et le nombre de fois qu'il a eu cette note
            note_max = None
            nb_eval_max = 0
            derniere_eval_max = None
            if evaluations.exists():
                note_max = evaluations.aggregate(Max('note'))['note__max']
                if note_max:
                    evals_max = evaluations.filter(note=note_max).order_by('-date_evaluation')
                    nb_eval_max = evals_max.count()
                    derniere_eval_max = evals_max.first()
            
            # Dernière évaluation (toutes notes confondues)
            derniere_eval = evaluations.first()
            
            exercice_data = {
                'id': exercice.id,
                'nom': exercice.nom,
                'note_max': note_max,
                'nb_eval_max': nb_eval_max,
                'commentaire': derniere_eval.commentaire if derniere_eval else '',
                'date_derniere_eval': derniere_eval.date_evaluation.strftime('%d/%m/%Y') if derniere_eval and derniere_eval.date_evaluation else '',
                'date_seance': derniere_eval.palanquee.seance.date.strftime('%d/%m/%Y') if derniere_eval and derniere_eval.palanquee and derniere_eval.palanquee.seance else '',
                'encadrant': derniere_eval.encadrant.nom_complet if derniere_eval and derniere_eval.encadrant else '',
                'has_evaluation': evaluations.exists()
            }
            
            eleve_data['exercices'].append(exercice_data)
        
        result['eleves_data'].append(eleve_data)
    
    return JsonResponse(result)

@login_required
def api_historique_eleve_exercice(request, eleve_id, exercice_id):
    """API AJAX pour charger l'historique complet d'un élève pour un exercice"""
    eleve = get_object_or_404(Adherent, pk=eleve_id, statut='eleve')
    exercice = get_object_or_404(Exercice, pk=exercice_id)
    
    # Récupérer toutes les évaluations de cet élève pour cet exercice
    evaluations = EvaluationExercice.objects.filter(
        eleve=eleve,
        exercice=exercice
    ).select_related('palanquee__seance', 'encadrant').order_by('-date_evaluation')
    
    result = {
        'eleve_nom': eleve.nom_complet,
        'exercice_nom': exercice.nom,
        'evaluations': []
    }
    
    for eval in evaluations:
        eval_data = {
            'id': eval.id,
            'date': eval.date_evaluation.strftime('%d/%m/%Y %H:%M'),
            'seance_date': eval.palanquee.seance.date.strftime('%d/%m/%Y') if eval.palanquee and eval.palanquee.seance else eval.date_evaluation.strftime('%d/%m/%Y'),
            'palanquee_nom': eval.palanquee.nom if eval.palanquee else 'Validation DT',
            'note': eval.note,
            'note_display': dict(EvaluationExercice._meta.get_field('note').flatchoices).get(eval.note, '') if eval.note else '',
            'etoiles': '*' * (eval.note or 0),
            'raison_non_realise': dict(EvaluationExercice.RAISON_NON_REALISE_CHOICES).get(eval.raison_non_realise, '') if eval.raison_non_realise else '',
            'commentaire': eval.commentaire,
            'encadrant': eval.encadrant.nom_complet if eval.encadrant else 'Validé par le DT'
        }
        result['evaluations'].append(eval_data)
    
    return JsonResponse(result)

@login_required
def suivi_eleves(request):
    """Vue principale pour le suivi de tous les élèves par section"""
    sections = Section.objects.all().order_by('nom')
    
    context = {
        'sections': sections,
    }
    return render(request, 'gestion/eleve_suivi.html', context)

@login_required
def api_suivi_eleves_section(request):
    """API AJAX pour charger les exercices et les données de tous les élèves selon la section"""
    from django.db.models import Max
    
    section_id = request.GET.get('section_id')
    
    if not section_id:
        return JsonResponse({'error': 'section_id requis'}, status=400)
    
    try:
        section = Section.objects.get(pk=section_id)
    except Section.DoesNotExist:
        return JsonResponse({'error': 'Section introuvable'}, status=404)
    
    # Récupérer les exercices de la section (via les compétences)
    competences = Competence.objects.filter(section=section).prefetch_related('exercices')
    exercices_ids = set()
    for comp in competences:
        exercices_ids.update(comp.exercices.filter(type=Exercice.TYPE_CLASSIQUE).values_list('id', flat=True))
    
    exercices = Exercice.objects.filter(id__in=exercices_ids).order_by('nom')
    
    # Récupérer TOUS les élèves de la section (pas seulement ceux inscrits à une séance)
    eleves = Adherent.objects.filter(
        statut='eleve',
        sections=section,
        actif=True
    ).order_by('nom', 'prenom')
    
    # Pour chaque exercice, préparer les données des élèves
    result = {
        'section_nom': section.get_nom_display(),
        'exercices': [],
        'eleves': []
    }
    
    for exercice in exercices:
        exercice_data = {
            'id': exercice.id,
            'nom': exercice.nom,
            'eleves_data': []
        }
        
        for eleve in eleves:
            # Récupérer toutes les évaluations de cet élève pour cet exercice (toutes séances confondues)
            evaluations = EvaluationExercice.objects.filter(
                eleve=eleve,
                exercice=exercice
            ).select_related('encadrant', 'palanquee__seance').order_by('-date_evaluation')
            
            # Trouver la note maximale
            note_max = None
            if evaluations.exists():
                note_max = evaluations.aggregate(Max('note'))['note__max']
            
            # Compter le nombre d'évaluations avec cette note maximale
            nb_eval_max = 0
            derniere_eval_max = None
            if note_max:
                evals_max = evaluations.filter(note=note_max).order_by('-date_evaluation')
                nb_eval_max = evals_max.count()
                # Dernière évaluation avec la note maximale
                derniere_eval_max = evals_max.first()
            
            # Dernière évaluation (toutes notes confondues)
            derniere_eval = evaluations.first()
            
            eleve_data = {
                'id': eleve.id,
                'nom': eleve.nom,
                'prenom': eleve.prenom,
                'nom_complet': eleve.nom_complet,
                'note_max': note_max,
                'nb_eval_max': nb_eval_max,
                'commentaire': derniere_eval.commentaire if derniere_eval else '',
                'date_derniere_eval': derniere_eval.date_evaluation.strftime('%d/%m/%Y') if derniere_eval and derniere_eval.date_evaluation else '',
                'date_seance': derniere_eval.palanquee.seance.date.strftime('%d/%m/%Y') if derniere_eval and derniere_eval.palanquee and derniere_eval.palanquee.seance else '',
                'encadrant_max': derniere_eval_max.encadrant.nom_complet if derniere_eval_max and derniere_eval_max.encadrant else '',
                'has_evaluation': evaluations.exists(),
            }
            
            exercice_data['eleves_data'].append(eleve_data)
        
        result['exercices'].append(exercice_data)
    
    # Liste des élèves pour référence
    result['eleves'] = [
        {'id': e.id, 'nom': e.nom, 'prenom': e.prenom, 'nom_complet': e.nom_complet}
        for e in eleves
    ]
    
    # Structure pour l'affichage par élève
    result['eleves_data'] = []
    for eleve in eleves:
        eleve_data = {
            'id': eleve.id,
            'nom': eleve.nom,
            'prenom': eleve.prenom,
            'nom_complet': eleve.nom_complet,
            'exercices': []
        }
        
        for exercice in exercices:
            # Récupérer toutes les évaluations de cet élève pour cet exercice
            evaluations = EvaluationExercice.objects.filter(
                eleve=eleve,
                exercice=exercice
            ).select_related('encadrant', 'palanquee__seance').order_by('-date_evaluation')
            
            # Trouver la note maximale et le nombre de fois qu'il a eu cette note
            note_max = None
            nb_eval_max = 0
            derniere_eval_max = None
            if evaluations.exists():
                note_max = evaluations.aggregate(Max('note'))['note__max']
                if note_max:
                    evals_max = evaluations.filter(note=note_max).order_by('-date_evaluation')
                    nb_eval_max = evals_max.count()
                    derniere_eval_max = evals_max.first()
            
            # Dernière évaluation (toutes notes confondues)
            derniere_eval = evaluations.first()
            
            exercice_data = {
                'id': exercice.id,
                'nom': exercice.nom,
                'note_max': note_max,
                'nb_eval_max': nb_eval_max,
                'commentaire': derniere_eval.commentaire if derniere_eval else '',
                'date_derniere_eval': derniere_eval.date_evaluation.strftime('%d/%m/%Y') if derniere_eval and derniere_eval.date_evaluation else '',
                'date_seance': derniere_eval.palanquee.seance.date.strftime('%d/%m/%Y') if derniere_eval and derniere_eval.palanquee and derniere_eval.palanquee.seance else '',
                'encadrant': derniere_eval.encadrant.nom_complet if derniere_eval and derniere_eval.encadrant else '',
                'has_evaluation': evaluations.exists()
            }
            
            eleve_data['exercices'].append(exercice_data)
        
        result['eleves_data'].append(eleve_data)
    
    return JsonResponse(result)


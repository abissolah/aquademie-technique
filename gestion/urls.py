from django.urls import path
from . import views
from .palanquee_views import (
    PalanqueeListView, PalanqueeDetailView, PalanqueeCreateView,
    PalanqueeUpdateView, PalanqueeDeleteView,
    palanquee_evaluation, palanquee_evaluation_view,
    generer_lien_evaluation, evaluation_publique,
    generer_fiche_palanquee_pdf,
    generer_programmes_palanquees_sortie_pdf,
    envoyer_lien_par_email
)
from .views import evaluations_list
from .seance_views import CommunicationSeanceView
from .views import api_modele_mail
from .views import supprimer_modele_mail
from .views import envoyer_pdf_palanquee_encadrant
from .views import CommunicationAdherentsView
from .views import supprimer_modele_mail_adherents
from . import inscription_views
from . import assistant_api

urlpatterns = [
    # URLs d'authentification
    path('login/', views.CustomLoginView.as_view(), name='login'),
    path('logout/', views.CustomLogoutView.as_view(), name='logout'),
    
    # URL d'accueil (dashboard)
    path('', views.dashboard, name='dashboard'),
    
    # Adhérents
    path('adherents/', views.AdherentListView.as_view(), name='adherent_list'),
    path('adherents/<int:pk>/', views.AdherentDetailView.as_view(), name='adherent_detail'),
    path('adherents/nouveau/', views.AdherentCreateView.as_view(), name='adherent_create'),
    path('adherents/<int:pk>/modifier/', views.AdherentUpdateView.as_view(), name='adherent_update'),
    path('adherents/<int:pk>/supprimer/', views.AdherentDeleteView.as_view(), name='adherent_delete'),
    path('adherents/<int:pk>/desactiver/', views.adherent_desactiver, name='adherent_desactiver'),
    path('adherents/import-excel/', views.import_adherents_excel, name='import_adherents_excel'),
    path('adherents/telecharger-modele/', views.download_excel_template, name='download_excel_template'),
    path('adherents/export-excel/', views.export_adherents_excel, name='export_adherents_excel'),
    path('adherents/inscription-2025-2026/', inscription_views.inscription_saison_fermee, name='adherent_public_create'),
    path('adherents/inscription-2025-2026/success/', inscription_views.inscription_saison_fermee, name='adherent_public_success'),
    path('adherents/inscription-2026-2027/', inscription_views.inscription_saison_etape1, name='adherent_public_inscription_etape1'),
    path('adherents/inscription-2026-2027/formulaire/', inscription_views.AdherentPublicCreateView2026.as_view(), name='adherent_public_create_2026_2027'),
    path('api/anciens-adherents/recherche/', inscription_views.api_recherche_anciens_adherents, name='api_recherche_anciens_adherents'),
    path('api/adherents-en-cours/recherche/', inscription_views.api_recherche_adherents_en_cours, name='api_recherche_adherents_en_cours'),
    path('webhooks/helloasso/', inscription_views.helloasso_webhook, name='helloasso_webhook'),
    path('adherents/<int:adherent_id>/valider-caci/', views.valider_caci, name='valider_caci'),
    path('adherents/<int:adherent_id>/valider-hello-asso/', views.valider_hello_asso, name='valider_hello_asso'),
    path('adherents/<int:adherent_id>/copier-caci/', views.copier_caci, name='copier_caci'),
    path('adherents/copier-tous-caci/', views.copier_tous_caci, name='copier_tous_caci'),
    path('adherents/<int:adherent_id>/creer-compte/', views.creer_compte_adherent, name='creer_compte_adherent'),
    path('adherents/affecter-section-masse/', views.affecter_section_masse, name='affecter_section_masse'),
    path('adherents/gestion-licences/', views.gestion_licences, name='gestion_licences'),
    path('adherents/gestion-licences/export-excel/', views.export_licences_excel, name='export_licences_excel'),
    path('api/adherents/<int:adherent_id>/statut-licence/', views.api_update_statut_licence, name='api_update_statut_licence'),
    path('adherents/communiquer/', CommunicationAdherentsView.as_view(), name='adherents_communiquer'),
    path('adherents/communiquer/exporter-destinataires/', views.exporter_destinataires_adherents_excel, name='exporter_destinataires_adherents_excel'),
    path('adherents/communiquer/historique/<int:mail_id>/supprimer/', views.supprimer_historique_mail_adherents, name='supprimer_historique_mail_adherents'),
    path('adherents/communiquer/liste-diffusion/<int:liste_id>/supprimer/', views.supprimer_liste_diffusion, name='supprimer_liste_diffusion'),
    
    # Élèves
    path('eleves/', views.EleveListView.as_view(), name='eleve_list'),
    path('eleves/suivi/', views.suivi_eleves, name='suivi_eleves'),
    path('eleves/api/suivi-section/', views.api_suivi_eleves_section, name='api_suivi_eleves_section'),
    path('eleves/<int:eleve_id>/suivi-formation/', views.suivi_formation_eleve, name='suivi_formation_eleve'),
    path('eleves/<int:eleve_id>/suivi-formation/pdf/', views.suivi_formation_eleve_pdf, name='suivi_formation_eleve_pdf'),
    path('eleves/<int:eleve_id>/suivi-evaluations/pdf/', views.suivi_evaluations_exercices_eleve_pdf, name='suivi_evaluations_exercices_eleve_pdf'),
    path('eleves/<int:eleve_id>/validation-dt/<int:exercice_id>/', views.validation_dt_eleve_exercice, name='validation_dt_eleve_exercice'),
    
    # Encadrants
    path('encadrants/', views.EncadrantListView.as_view(), name='encadrant_list'),
    
    # Sections
    path('sections/', views.SectionListView.as_view(), name='section_list'),
    path('sections/<int:pk>/', views.SectionDetailView.as_view(), name='section_detail'),
    path('sections/nouvelle/', views.SectionCreateView.as_view(), name='section_create'),
    path('sections/<int:pk>/modifier/', views.SectionUpdateView.as_view(), name='section_update'),
    path('sections/<int:pk>/supprimer/', views.SectionDeleteView.as_view(), name='section_delete'),
    
    # Compétences
    path('competences/', views.CompetenceListView.as_view(), name='competence_list'),
    path('competences/nouvelle/', views.CompetenceCreateView.as_view(), name='competence_create'),
    path('competences/<int:pk>/modifier/', views.CompetenceUpdateView.as_view(), name='competence_update'),
    path('competences/<int:pk>/supprimer/', views.CompetenceDeleteView.as_view(), name='competence_delete'),
    path('competences/<int:pk>/', views.CompetenceDetailView.as_view(), name='competence_detail'),
    
    # Groupes de compétences
    path('groupes-competences/', views.GroupeCompetenceListView.as_view(), name='groupe_competence_list'),
    path('groupes-competences/export-pdf/', views.exporter_groupes_competences_pdf, name='exporter_groupes_competences_pdf'),
    path('groupes-competences/export-pdf-evaluation/', views.exporter_groupes_competences_evaluation_pdf, name='exporter_groupes_competences_evaluation_pdf'),
    path('groupes-competences/nouveau/', views.GroupeCompetenceCreateView.as_view(), name='groupe_competence_create'),
    path('groupes-competences/<int:pk>/modifier/', views.GroupeCompetenceUpdateView.as_view(), name='groupe_competence_update'),
    path('groupes-competences/<int:pk>/supprimer/', views.GroupeCompetenceDeleteView.as_view(), name='groupe_competence_delete'),
    path('groupes-competences/<int:pk>/', views.GroupeCompetenceDetailView.as_view(), name='groupe_competence_detail'),
    
    # Séances
    path('seances/', views.SeanceListView.as_view(), name='seance_list'),
    path('seances/<int:pk>/', views.SeanceDetailView.as_view(), name='seance_detail'),
    path('seances/nouvelle/', views.SeanceCreateView.as_view(), name='seance_create'),
    path('seances/<int:pk>/modifier/', views.SeanceUpdateView.as_view(), name='seance_update'),
    path('seances/<int:pk>/supprimer/', views.SeanceDeleteView.as_view(), name='seance_delete'),
    path('seances/<int:seance_id>/generer-lien-inscription/', views.generer_lien_inscription_seance, name='generer_lien_inscription_seance'),
    path('seances/<int:seance_id>/envoyer-invitation/', views.envoyer_mail_invitation_seance, name='envoyer_mail_invitation_seance'),
    path('seances/<int:seance_id>/exporter-destinataires-invitation/', views.exporter_destinataires_invitation_excel, name='exporter_destinataires_invitation_excel'),
    path('seances/<int:seance_id>/exporter-inscrits/', views.exporter_inscrits_seance, name='exporter_inscrits_seance'),
    path('seances/<int:seance_id>/exporter-covoiturage/', views.exporter_covoiturage_seance, name='exporter_covoiturage_seance'),
    path('seances/<int:seance_id>/importer-palanquees/', views.importer_palanquees_seance, name='importer_palanquees_seance'),
    path('seances/<int:seance_id>/creer-palanquees/', views.creer_palanquees, name='creer_palanquees'),
    path('seances/<int:seance_id>/fiche-securite/', views.generer_fiche_securite, name='generer_fiche_securite'),
    path('seances/<int:seance_id>/fiche-securite-excel/', views.generer_fiche_securite_excel, name='generer_fiche_securite_excel'),
    path('seances/<int:seance_id>/admin-inscription/', views.admin_inscription_seance, name='admin_inscription_seance'),
    path('api/corps-mail-pdf-palanquees/', views.api_corps_mail_pdf_palanquees, name='api_corps_mail_pdf_palanquees'),
    path('seances/<int:seance_id>/envoyer-pdf-palanquees/', views.envoyer_pdf_palanquees_encadrants, name='envoyer_pdf_palanquees_encadrants'),
    path('seances/<int:seance_id>/envoyer-mail-covoiturage/', views.envoyer_mail_covoiturage, name='envoyer_mail_covoiturage'),
    path('seances/<int:seance_id>/exporter-destinataires-covoiturage/', views.exporter_destinataires_covoiturage_excel, name='exporter_destinataires_covoiturage_excel'),
    path('seances/<int:seance_id>/envoyer-liens-evaluation/', views.envoyer_liens_evaluation_encadrants, name='envoyer_liens_evaluation_encadrants'),
    path('seances/<int:seance_id>/exporter-destinataires-evaluation/', views.exporter_destinataires_evaluation_excel, name='exporter_destinataires_evaluation_excel'),
    path('seances/<int:seance_id>/exporter-destinataires-pdf/', views.exporter_destinataires_pdf_excel, name='exporter_destinataires_pdf_excel'),
    path('seances/export-participations-encadrants/', views.exporter_participations_encadrants_excel, name='exporter_participations_encadrants_excel'),
    path('seances/<int:pk>/communiquer/', CommunicationSeanceView.as_view(), name='seance_communiquer'),
    path('seances/<int:seance_id>/exporter-destinataires-communication/', views.exporter_destinataires_communication_excel, name='exporter_destinataires_communication_excel'),
    path('seances/<int:seance_id>/suivi-inscrits/', views.suivi_inscrits_seance, name='suivi_inscrits_seance'),
    path('seances/<int:seance_id>/api/suivi-inscrits-section/', views.api_suivi_inscrits_section, name='api_suivi_inscrits_section'),
    path('api/historique-eleve-exercice/<int:eleve_id>/<int:exercice_id>/', views.api_historique_eleve_exercice, name='api_historique_eleve_exercice'),
    path('seances/<int:seance_id>/changer-role-inscription/', views.changer_role_inscription_seance, name='changer_role_inscription_seance'),

    # Sorties en mer
    path('sorties/', views.SortieListView.as_view(), name='sortie_list'),
    path('sorties/<int:pk>/', views.SortieDetailView.as_view(), name='sortie_detail'),
    path('sorties/nouvelle/', views.SortieCreateView.as_view(), name='sortie_create'),
    path('sorties/<int:pk>/modifier/', views.SortieUpdateView.as_view(), name='sortie_update'),
    path('sorties/<int:pk>/supprimer/', views.SortieDeleteView.as_view(), name='sortie_delete'),
    path('sorties/<int:seance_id>/creer-palanquees/', views.creer_palanquees, name='sortie_creer_palanquees'),
    path('sorties/<int:seance_id>/fiche-securite-excel/', views.generer_fiche_securite_excel, name='sortie_generer_fiche_securite_excel'),
    path('sorties/<int:seance_id>/admin-inscription/', views.admin_inscription_seance, name='sortie_admin_inscription_seance'),
    path('sorties/<int:seance_id>/envoyer-pdf-palanquees/', views.envoyer_pdf_palanquees_encadrants, name='sortie_envoyer_pdf_palanquees_encadrants'),
    path('sorties/<int:seance_id>/envoyer-liens-evaluation/', views.envoyer_liens_evaluation_encadrants, name='sortie_envoyer_liens_evaluation_encadrants'),
    path('sorties/<int:seance_id>/exporter-destinataires-evaluation/', views.exporter_destinataires_evaluation_excel, name='sortie_exporter_destinataires_evaluation_excel'),
    path('sorties/<int:seance_id>/exporter-destinataires-pdf/', views.exporter_destinataires_pdf_excel, name='sortie_exporter_destinataires_pdf_excel'),
    path('sorties/<int:seance_id>/changer-role-inscription/', views.changer_role_inscription_seance, name='sortie_changer_role_inscription_seance'),
    path('sorties/<int:seance_id>/export-excel/', views.exporter_inscrits_seance_excel, name='sortie_exporter_inscrits_seance_excel'),
    path('sorties/<int:seance_id>/evaluations/', views.sortie_evaluations, name='sortie_evaluations'),
    path('sorties/<int:seance_id>/dupliquer-inscrits/', views.dupliquer_inscrits_sortie, name='dupliquer_inscrits_sortie'),
    path('sorties/<int:seance_id>/dupliquer-inscrits-palanquees/', views.dupliquer_inscrits_palanquees_sortie, name='dupliquer_inscrits_palanquees_sortie'),
    path(
        'sorties/<int:seance_id>/programmes-palanquees-pdf/',
        generer_programmes_palanquees_sortie_pdf,
        name='sortie_programmes_palanquees_pdf',
    ),
    
    # Palanquées
    path('palanquees/', PalanqueeListView.as_view(), name='palanquee_list'),
    path('palanquees/<int:pk>/', PalanqueeDetailView.as_view(), name='palanquee_detail'),
    path('palanquees/nouvelle/', PalanqueeCreateView.as_view(), name='palanquee_create'),
    path('palanquees/<int:pk>/modifier/', PalanqueeUpdateView.as_view(), name='palanquee_update'),
    path('palanquees/<int:pk>/supprimer/', PalanqueeDeleteView.as_view(), name='palanquee_delete'),
    path('palanquees/<int:palanquee_id>/envoyer-fiche/', envoyer_pdf_palanquee_encadrant, name='envoyer_pdf_palanquee_encadrant'),
    
    # Évaluations des palanquées
    path('palanquees/<int:pk>/evaluation/', palanquee_evaluation, name='palanquee_evaluation'),
    path('palanquees/<int:pk>/evaluation/voir/', palanquee_evaluation_view, name='palanquee_evaluation_view'),
    
    # Liens d'évaluation
    path('palanquees/<int:pk>/generer-lien/', generer_lien_evaluation, name='generer_lien_evaluation'),
    path('palanquees/<int:pk>/envoyer-email/', envoyer_lien_par_email, name='envoyer_lien_par_email'),
    path('evaluation/<str:token>/', evaluation_publique, name='evaluation_publique'),
    
    # Génération de PDF
    path('palanquees/<int:pk>/pdf/', generer_fiche_palanquee_pdf, name='generer_fiche_palanquee_pdf'),
    
    # Évaluations
    path('evaluations/<int:pk>/', views.evaluation_detail, name='evaluation_detail'),
    path('evaluations/<int:pk>/modifier/', views.evaluation_update, name='evaluation_update'),
    path('evaluations/<int:pk>/supprimer/', views.evaluation_delete, name='evaluation_delete'),
    
    # Lieux
    path('lieux/', views.LieuListView.as_view(), name='lieu_list'),
    path('lieux/nouveau/', views.LieuCreateView.as_view(), name='lieu_create'),
    path('lieux/<int:pk>/modifier/', views.LieuUpdateView.as_view(), name='lieu_update'),
    path('lieux/<int:pk>/supprimer/', views.LieuDeleteView.as_view(), name='lieu_delete'),
    
    # Exercices
    path('exercices/', views.ExerciceListView.as_view(), name='exercice_list'),
    path('exercices/nouveau/', views.ExerciceCreateView.as_view(), name='exercice_create'),
    path('exercices/<int:pk>/modifier/', views.ExerciceUpdateView.as_view(), name='exercice_update'),
    path('exercices/<int:pk>/supprimer/', views.ExerciceDeleteView.as_view(), name='exercice_delete'),
    path('exercices-evaluation/', views.ExerciceEvaluationListView.as_view(), name='exercice_evaluation_list'),
    path('exercices-evaluation/nouveau/', views.ExerciceEvaluationCreateView.as_view(), name='exercice_evaluation_create'),
    path('exercices-evaluation/<int:pk>/modifier/', views.ExerciceEvaluationUpdateView.as_view(), name='exercice_evaluation_update'),
    path('exercices-evaluation/<int:pk>/supprimer/', views.ExerciceEvaluationDeleteView.as_view(), name='exercice_evaluation_delete'),
    path('exercices-evaluation/import-excel/', views.import_exercices_evaluation_excel, name='import_exercices_evaluation_excel'),
    
    # APIs
    path('api/competences-section/', views.get_competences_section, name='get_competences_section'),
    path('api/eleves-section/', views.get_eleves_section, name='get_eleves_section'),
    path('api/palanquees-seance/<int:seance_id>/', views.get_palanquees_seance, name='get_palanquees_seance'),
    path('api/dupliquer-exercices-palanquee/', views.dupliquer_exercices_palanquee, name='dupliquer_exercices_palanquee'),
    path('inscription/<uuid:uuid>/', views.inscription_seance_uuid, name='inscription_seance_uuid'),
    path('api/membres-app/', views.api_membres_app, name='api_membres_app'),
    path('api/inscrire-membre-app/', views.api_inscrire_membre_app, name='api_inscrire_membre_app'),
    path('api/recherche-non-membre/', views.api_recherche_non_membre, name='api_recherche_non_membre'),
    path('api/liste-non-adherents-actifs/', views.api_liste_non_adherents_actifs, name='api_liste_non_adherents_actifs'),
    path('api/details-non-adherent/<int:adherent_id>/', views.api_details_non_adherent, name='api_details_non_adherent'),
    path('api/inscrire-non-membre/', views.api_inscrire_non_membre, name='api_inscrire_non_membre'),
    path('inscription/<int:inscription_id>/supprimer/', views.supprimer_inscription_seance, name='supprimer_inscription_seance'),
    path('liste-attente/<int:attente_id>/supprimer/', views.supprimer_liste_attente_seance, name='supprimer_liste_attente_seance'),
    path('envoyer-mail-inscription/', views.envoyer_mail_inscription, name='envoyer_mail_inscription'),
    path('adherents/inscription/2025-2026/', inscription_views.inscription_saison_fermee, name='adherent_public_create_2025_2026'),
    # Export Excel des inscrits (admin)
    path('seances/<int:seance_id>/export-excel/', views.exporter_inscrits_seance_excel, name='exporter_inscrits_seance_excel'),
    path('api/modele-mail/<int:modele_id>/', api_modele_mail, name='api_modele_mail'),
    path('modele-mail/<int:modele_id>/supprimer/', supprimer_modele_mail, name='supprimer_modele_mail'),
    path('modele-mail-adherents/<int:modele_id>/supprimer/', supprimer_modele_mail_adherents, name='supprimer_modele_mail_adherents'),
    path('api/modele-mail-adherents/<int:modele_id>/', views.api_modele_mail_adherents, name='api_modele_mail_adherents'),
    path('api/assistant/sections/', assistant_api.sections, name='api_assistant_sections'),
    path('api/assistant/eleves/', assistant_api.eleves, name='api_assistant_eleves'),
    path('api/assistant/eleves/<int:eleve_id>/suivi/', assistant_api.suivi_eleve, name='api_assistant_suivi_eleve'),
    path('api/assistant/sections/<int:section_id>/comparaison/', assistant_api.comparaison_section, name='api_assistant_comparaison'),
    path('api/assistant/sections/<int:section_id>/exercices/', assistant_api.catalogue_exercices, name='api_assistant_catalogue'),
    path('api/assistant/palanquees/', assistant_api.palanquees, name='api_assistant_palanquees'),
    path('api/assistant/palanquees/<int:palanquee_id>/', assistant_api.palanquee_detail, name='api_assistant_palanquee_detail'),
    path('api/assistant/seances/', assistant_api.seances, name='api_assistant_seances'),
    path('api/assistant/seances/<int:seance_id>/', assistant_api.seance_detail, name='api_assistant_seance_detail'),
]
urlpatterns += [
    path('evaluations/', evaluations_list, name='evaluations_list'),
] 
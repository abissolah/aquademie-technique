from django.db import models
from django.contrib.auth.models import User
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db.models import Q
import uuid
from django.contrib.auth import get_user_model

class Section(models.Model):
    SECTIONS_CHOICES = [
        ('bapteme', 'Baptême'),
        ('prepa_niveau1', 'Prépa Niveau 1'),
        ('prepa_niveau2', 'Prépa Niveau 2'),
        ('prepa_niveau3', 'Prépa Niveau 3'),
        ('prepa_niveau4', 'Prépa Niveau 4'),
        ('niveau3', 'Niveau 3'),
        ('niveau4', 'Niveau 4'),
        ('encadrant', 'Encadrant'),
    ]
    
    nom = models.CharField(max_length=20, choices=SECTIONS_CHOICES, unique=True)
    description = models.TextField(blank=True)
    
    class Meta:
        verbose_name = "Section"
        verbose_name_plural = "Sections"
    
    def __str__(self):
        return self.get_nom_display()

class Adherent(models.Model):
    NIVEAUX_CHOICES = [
        ('debutant', 'Débutant'),
        ('niveau1', 'Niveau 1'),
        ('niveau2', 'Niveau 2'),
        ('niveau3', 'Niveau 3'),
        ('niveau4', 'Niveau 4 (GP)'),
        ('initiateur1', 'Initiateur 1'),
        ('initiateur2', 'Initiateur 2'),
        ('moniteur_federal1', 'Moniteur fédéral 1'),
        ('moniteur_federal2', 'Moniteur fédéral 2'),
    ]
    
    STATUT_CHOICES = [
        ('eleve', 'Élève'),
        ('encadrant', 'Encadrant'),
    ]

    STATUT_LICENCE_CHOICES = [
        ('a_valider', 'À valider'),
        ('valide', 'Valide'),
        ('externe', 'Externe'),
    ]
    
    TYPE_PERSONNE_CHOICES = [
        ('adherent', 'Adhérent du club'),
        ('non_adherent', 'Non adhérent (invité, renfort, autre club)'),
    ]
    type_personne = models.CharField(max_length=20, choices=TYPE_PERSONNE_CHOICES, default='adherent', verbose_name="Type de personne")
    caci_fichier = models.FileField(upload_to='caci/', blank=True, null=True, verbose_name="Fichier CACI")
    caci_valide = models.BooleanField("CACI validé", default=False)
    
    nom = models.CharField(max_length=100)
    prenom = models.CharField(max_length=100)
    date_naissance = models.DateField()
    adresse = models.TextField()
    code_postal = models.CharField(max_length=10, blank=True, verbose_name="Code postal")
    ville = models.CharField(max_length=100, blank=True, verbose_name="Ville")
    email = models.EmailField()
    telephone = models.CharField(max_length=20)
    photo = models.ImageField(upload_to='photos_adherents/', blank=True, null=True)
    numero_licence = models.CharField(max_length=50, blank=True, null=True, verbose_name="Numéro de licence")
    ASSURANCE_CHOICES = [
        ('', 'Aucune assurance'),
        ('Piscine', 'Piscine'),
        ('Loisir 1', 'Loisir 1'),
        ('Loisir 2', 'Loisir 2'),
        ('Loisir 3', 'Loisir 3'),
        ('Loisir Top 1', 'Loisir Top 1'),
        ('Loisir Top 2', 'Loisir Top 2'),
        ('Loisir Top 3', 'Loisir Top 3'),
    ]
    assurance = models.CharField(max_length=20, choices=ASSURANCE_CHOICES, blank=True, default='', verbose_name="Assurance")
    date_delivrance_caci = models.DateField(verbose_name="Date de délivrance du CACI", null=True, blank=True)
    niveau = models.CharField(max_length=20, choices=NIVEAUX_CHOICES)
    statut = models.CharField(max_length=10, choices=STATUT_CHOICES, default='eleve')
    statut_licence = models.CharField(
        max_length=20,
        choices=STATUT_LICENCE_CHOICES,
        default='a_valider',
        verbose_name="Statut de licence",
    )
    sections = models.ManyToManyField(Section, related_name='adherents', blank=True, verbose_name="Sections")
    date_creation = models.DateTimeField(auto_now_add=True)
    date_modification = models.DateTimeField(auto_now=True)
    user = models.OneToOneField(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='adherent_profile')
    actif = models.BooleanField(default=True, verbose_name="Actif")
    ancien_adherent = models.ForeignKey(
        'AncienAdherent',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='reinscriptions',
        verbose_name="Ancien adhérent (saison précédente)",
    )
    inscription_hello_asso = models.BooleanField(
        default=False,
        verbose_name="Inscription Hello Asso réalisée",
    )
    autres_brevets = models.CharField(
        max_length=255,
        blank=True,
        default='',
        verbose_name="Autres brevets (sous niveau)",
        help_text="Ex. : RIFAP, NITROX, etc.",
    )
    nombre_plongees_milieu_naturel = models.CharField(
        max_length=50,
        blank=True,
        default='',
        verbose_name="Nombre de plongées en milieu naturel",
    )
    souhait_perfectionnement_niveau_actuel = models.BooleanField(
        default=False,
        verbose_name="Souhait de perfectionnement au niveau actuel",
    )
    preparation_niveau_superieur = models.BooleanField(
        default=False,
        verbose_name="Je souhaite me préparer au niveau supérieur",
    )
    personne_urgence = models.CharField(
        max_length=255,
        blank=True,
        default='',
        verbose_name="Personne à prévenir en cas d'accident",
        help_text="Nom, prénom, ville, téléphone",
    )
    acceptation_diffusion_image = models.BooleanField(
        default=False,
        verbose_name=(
            "J'accepte la diffusion de mon image sur le site internet du club "
            "ainsi que sur les impressions destinées à faire connaître les activités du club."
        ),
    )

    class Meta:
        verbose_name = "Adhérent"
        verbose_name_plural = "Adhérents"
        ordering = ['nom', 'prenom']
    
    def __str__(self):
        return f"{self.nom} {self.prenom}"
    
    @property
    def nom_complet(self):
        return f"{self.nom} {self.prenom}"

    @property
    def caci_fichier_effectif(self):
        if self.caci_fichier:
            return self.caci_fichier
        if self.ancien_adherent and self.ancien_adherent.caci_fichier:
            return self.ancien_adherent.caci_fichier
        return None

    @property
    def caci_fichier_effectif_url(self):
        fichier = self.caci_fichier_effectif
        return fichier.url if fichier else None

    def a_fichier_caci(self):
        return self.caci_fichier_effectif is not None

    def save(self, *args, **kwargs):
        if self.nom:
            self.nom = self.nom.upper()
        if self.prenom:
            self.prenom = self.prenom.capitalize()
        super().save(*args, **kwargs)
        # Synchronisation du groupe utilisateur (préserve les groupes codir et voyage)
        if self.user:
            from django.contrib.auth.models import Group
            if self.statut == 'eleve':
                group_name = 'eleve'
            elif self.statut == 'encadrant':
                group_name = 'encadrant'
            else:
                group_name = 'admin'
            group, _ = Group.objects.get_or_create(name=group_name)
            keep_codir = self.user.groups.filter(name='codir').exists()
            keep_voyage = self.user.groups.filter(name='voyage').exists()
            self.user.groups.clear()
            self.user.groups.add(group)
            if keep_codir:
                codir_group, _ = Group.objects.get_or_create(name='codir')
                self.user.groups.add(codir_group)
            if keep_voyage:
                voyage_group, _ = Group.objects.get_or_create(name='voyage')
                self.user.groups.add(voyage_group)


class AncienAdherent(models.Model):
    """Archive des adhérents d'une saison passée (ex. 2025-2026)."""
    saison = models.CharField(max_length=20, default='2025-2026', verbose_name="Saison")
    caci_fichier = models.FileField(
        upload_to='anciens_adherents/caci/',
        blank=True,
        null=True,
        verbose_name="Fichier CACI",
    )
    nom = models.CharField(max_length=100)
    prenom = models.CharField(max_length=100)
    date_naissance = models.DateField()
    adresse = models.TextField()
    code_postal = models.CharField(max_length=10, blank=True, verbose_name="Code postal")
    ville = models.CharField(max_length=100, blank=True, verbose_name="Ville")
    email = models.EmailField()
    telephone = models.CharField(max_length=20)
    photo = models.ImageField(upload_to='anciens_adherents/photos/', blank=True, null=True)
    numero_licence = models.CharField(max_length=50, blank=True, null=True, verbose_name="Numéro de licence")
    assurance = models.CharField(max_length=20, choices=Adherent.ASSURANCE_CHOICES, blank=True, default='', verbose_name="Assurance")
    date_delivrance_caci = models.DateField(verbose_name="Date de délivrance du CACI", null=True, blank=True)
    niveau = models.CharField(max_length=20, choices=Adherent.NIVEAUX_CHOICES)
    statut = models.CharField(max_length=10, choices=Adherent.STATUT_CHOICES, default='eleve')
    sections = models.ManyToManyField(Section, related_name='anciens_adherents', blank=True, verbose_name="Sections")
    autres_brevets = models.CharField(
        max_length=255,
        blank=True,
        default='',
        verbose_name="Autres brevets (sous niveau)",
    )
    nombre_plongees_milieu_naturel = models.CharField(
        max_length=50,
        blank=True,
        default='',
        verbose_name="Nombre de plongées en milieu naturel",
    )
    souhait_perfectionnement_niveau_actuel = models.BooleanField(
        default=False,
        verbose_name="Souhait de perfectionnement au niveau actuel",
    )
    preparation_niveau_superieur = models.BooleanField(
        default=False,
        verbose_name="Je souhaite me préparer au niveau supérieur",
    )
    personne_urgence = models.CharField(
        max_length=255,
        blank=True,
        default='',
        verbose_name="Personne à prévenir en cas d'accident",
    )
    acceptation_diffusion_image = models.BooleanField(
        default=False,
        verbose_name="Acceptation diffusion d'image",
    )
    date_archivage = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Ancien adhérent"
        verbose_name_plural = "Anciens adhérents"
        ordering = ['nom', 'prenom']

    def __str__(self):
        return f"{self.nom} {self.prenom} ({self.saison})"

    @property
    def nom_complet(self):
        return f"{self.nom} {self.prenom}"

    def save(self, *args, **kwargs):
        if self.nom:
            self.nom = self.nom.upper()
        if self.prenom:
            self.prenom = self.prenom.capitalize()
        super().save(*args, **kwargs)


class Exercice(models.Model):
    TYPE_CLASSIQUE = 'classique'
    TYPE_EVALUATION = 'evaluation'
    TYPE_CHOICES = [
        (TYPE_CLASSIQUE, 'Exercice classique'),
        (TYPE_EVALUATION, "Exercice d'évaluation"),
    ]

    nom = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    type = models.CharField(max_length=20, choices=TYPE_CHOICES, default=TYPE_CLASSIQUE)

    class Meta:
        verbose_name = "Exercice"
        verbose_name_plural = "Exercices"
        ordering = ['nom']

    def __str__(self):
        return self.nom

class Competence(models.Model):
    nom = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    section = models.ForeignKey(Section, on_delete=models.CASCADE, related_name='competences')
    exercices = models.ManyToManyField('Exercice', related_name='competences', blank=True, verbose_name="Exercices")
    
    class Meta:
        verbose_name = "Compétence"
        verbose_name_plural = "Compétences"
        ordering = ['section', 'nom']
    
    def __str__(self):
        return f"{self.section.get_nom_display()} - {self.nom}"

class GroupeCompetence(models.Model):
    section = models.ForeignKey(Section, on_delete=models.CASCADE, related_name='groupes_competences')
    intitule = models.CharField(max_length=200)
    competences = models.ManyToManyField(Competence, related_name='groupes')
    competences_attendues = models.TextField()
    technique = models.TextField()
    modalites_evaluation = models.TextField()
    comportements = models.TextField(blank=True)
    theorie = models.TextField(blank=True)
    
    class Meta:
        verbose_name = "Groupe de compétences"
        verbose_name_plural = "Groupes de compétences"
        ordering = ['section', 'intitule']
    
    def __str__(self):
        return f"{self.section.get_nom_display()} - {self.intitule}"

class Lieu(models.Model):
    nom = models.CharField(max_length=200)
    adresse = models.CharField(max_length=255)
    code_postal = models.CharField(max_length=10)
    ville = models.CharField(max_length=100)

    class Meta:
        verbose_name = "Lieu"
        verbose_name_plural = "Lieux"
        ordering = ['nom', 'ville']

    def __str__(self):
        return f"{self.nom} - {self.ville}"

class Seance(models.Model):
    TYPE_SEANCE = 'seance'
    TYPE_SORTIE = 'sortie'
    TYPE_CHOICES = [
        (TYPE_SEANCE, 'Séance'),
        (TYPE_SORTIE, 'Sortie en mer'),
    ]

    date = models.DateField()
    heure_debut = models.TimeField(verbose_name="Heure de début", null=True, blank=True)
    heure_fin = models.TimeField(verbose_name="Heure de fin", null=True, blank=True)
    lieu = models.ForeignKey(Lieu, on_delete=models.PROTECT, related_name='seances', null=True, blank=True)
    type = models.CharField(max_length=20, choices=TYPE_CHOICES, default=TYPE_SEANCE)
    directeur_plongee = models.ForeignKey(
        Adherent,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='seances_dirigees',
        limit_choices_to={'statut': 'encadrant'},
        verbose_name="Directeur de plongée"
    )
    presence_president = models.BooleanField("Présence du président", default=False)
    date_creation = models.DateTimeField(auto_now_add=True)
    date_modification = models.DateTimeField(auto_now=True)
    fiche_securite_previsionnelle = models.FileField(
        upload_to='fiches_securite_previsionnelles/',
        blank=True,
        null=True,
        verbose_name="Fiche de sécu prévisionnelle"
    )
    fiche_securite_validee = models.FileField(
        upload_to='fiches_securite_validees/',
        blank=True,
        null=True,
        verbose_name="Fiche de sécu validée"
    )
    
    class Meta:
        verbose_name = "Séance"
        verbose_name_plural = "Séances"
        ordering = ['-date', 'lieu']
        constraints = [
            models.CheckConstraint(
                check=Q(type='sortie') | Q(lieu__isnull=False),
                name='seance_lieu_required_for_classic_seance',
            ),
        ]
    
    def __str__(self):
        return f"{self.date} - {self.lieu or ''}".strip()
    
    @property
    def palanques_count(self):
        return self.palanques.count()

    @property
    def est_sortie(self):
        return self.type == self.TYPE_SORTIE

class Palanquee(models.Model):
    nom = models.CharField(max_length=200)
    seance = models.ForeignKey(Seance, on_delete=models.CASCADE, related_name='palanques')
    section = models.ForeignKey(Section, on_delete=models.CASCADE, related_name='palanques')
    encadrant = models.ForeignKey(Adherent, on_delete=models.SET_NULL, null=True, blank=True, related_name='palanques_encadrees', limit_choices_to={'statut': 'encadrant'})
    competences = models.ManyToManyField(Competence, related_name='palanques')
    precision_exercices = models.TextField()
    duree = models.IntegerField("Durée (minutes)", null=True, blank=True)
    profondeur_max = models.IntegerField("Profondeur max (mètres)", null=True, blank=True)
    date_creation = models.DateTimeField(auto_now_add=True)
    date_modification = models.DateTimeField(auto_now=True)
    eleves = models.ManyToManyField(Adherent, through='PalanqueeEleve', related_name='palanques_suivies', limit_choices_to={'statut': 'eleve'})
    exercices_prevus = models.ManyToManyField('Exercice', related_name='palanquees_prevues', blank=True, verbose_name="Exercices prévus")
    
    class Meta:
        verbose_name = "Palanquée"
        verbose_name_plural = "Palanquées"
        ordering = ['seance__date', 'nom']
    
    def __str__(self):
        return f"{self.seance.date} - {self.nom} - {self.encadrant.nom_complet}"

    def type_exercice_attendu(self):
        return Exercice.TYPE_EVALUATION if self.seance.est_sortie else Exercice.TYPE_CLASSIQUE

    def exercices_prevus_pour_seance(self):
        type_exercice = self.type_exercice_attendu()
        exercices_ids = set()
        for comp in self.section.competences.prefetch_related('exercices'):
            exercices_ids.update(
                comp.exercices.filter(type=type_exercice).values_list('id', flat=True)
            )
        return self.exercices_prevus.filter(id__in=exercices_ids).order_by('nom')

class Evaluation(models.Model):
    palanquee = models.ForeignKey(Palanquee, on_delete=models.CASCADE, related_name='evaluations')
    eleve = models.ForeignKey(Adherent, on_delete=models.CASCADE, related_name='evaluations_recues', limit_choices_to={'statut': 'eleve'})
    competence = models.ForeignKey(Competence, on_delete=models.CASCADE, related_name='evaluations')
    note = models.IntegerField(validators=[MinValueValidator(0), MaxValueValidator(5)], help_text="0 = pas maîtrisé, 5 = parfaitement maîtrisé")
    commentaire = models.TextField(blank=True)
    date_evaluation = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        verbose_name = "Évaluation"
        verbose_name_plural = "Évaluations"
        unique_together = ['palanquee', 'eleve', 'competence']
    
    def __str__(self):
        return f"{self.palanquee} - {self.eleve.nom_complet} - {self.competence.nom} ({self.note}/5)"

class LienEvaluation(models.Model):
    palanquee = models.ForeignKey(Palanquee, on_delete=models.CASCADE, related_name='liens_evaluation')
    token = models.UUIDField(default=uuid.uuid4, unique=True)
    date_creation = models.DateTimeField(auto_now_add=True)
    date_expiration = models.DateTimeField()
    est_valide = models.BooleanField(default=True)
    
    class Meta:
        verbose_name = "Lien d'évaluation"
        verbose_name_plural = "Liens d'évaluation"
    
    def __str__(self):
        return f"Lien évaluation {self.palanquee} - {self.token}"
    
    @property
    def url_evaluation(self):
        return f"/evaluation/{self.token}/"

class LienInscriptionSeance(models.Model):
    seance = models.ForeignKey('Seance', on_delete=models.CASCADE, related_name='liens_inscription')
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    date_expiration = models.DateTimeField()

    def __str__(self):
        return f"Lien pour {self.seance} (expire le {self.date_expiration})"

MAX_INSCRITS_SEANCE_LIEN = 45

MESSAGE_LISTE_ATTENTE_PROPOSEE = (
    "Le nombre maximum d'inscrits est atteint. "
    "Si vous le souhaitez, vous pouvez être mis en liste d'attente en cas de désistement."
)


class InscriptionSeance(models.Model):
    COVOITURAGE_CHOICES = [
        ("none", "Je ne souhaite pas de covoiturage"),
        ("propose", "Je peux proposer du covoiturage"),
        ("besoin", "J'aurai besoin de covoiturage"),
    ]
    ROLE_POUR_SEANCE_CHOICES = [
        ("encadrant", "Encadrant"),
        ("eleve", "Passer en élève pour la séance"),
    ]
    seance = models.ForeignKey('Seance', on_delete=models.CASCADE, related_name='inscriptions')
    personne = models.ForeignKey('Adherent', on_delete=models.CASCADE, related_name='inscriptions_seance')
    date_inscription = models.DateTimeField(auto_now_add=True)
    covoiturage = models.CharField(max_length=10, choices=COVOITURAGE_CHOICES, blank=True, null=True, verbose_name="Covoiturage")
    lieu_covoiturage = models.CharField(max_length=200, blank=True, null=True, verbose_name="Lieu de prise en charge du covoiturage")
    role_pour_seance = models.CharField(
        max_length=20,
        choices=ROLE_POUR_SEANCE_CHOICES,
        default="encadrant",
        verbose_name="Rôle pour cette séance"
    )
    class Meta:
        unique_together = ('seance', 'personne')
    def __str__(self):
        return f"{self.personne} inscrit à {self.seance} le {self.date_inscription}"


class ListeAttenteSeance(models.Model):
    seance = models.ForeignKey('Seance', on_delete=models.CASCADE, related_name='liste_attente')
    personne = models.ForeignKey('Adherent', on_delete=models.CASCADE, related_name='listes_attente_seance')
    date_inscription = models.DateTimeField(auto_now_add=True)
    covoiturage = models.CharField(
        max_length=10,
        choices=InscriptionSeance.COVOITURAGE_CHOICES,
        blank=True,
        null=True,
        verbose_name="Covoiturage",
    )
    lieu_covoiturage = models.CharField(
        max_length=200,
        blank=True,
        null=True,
        verbose_name="Lieu de prise en charge du covoiturage",
    )

    class Meta:
        unique_together = ('seance', 'personne')
        ordering = ['date_inscription']

    def __str__(self):
        return f"{self.personne} en liste d'attente pour {self.seance} le {self.date_inscription}"

class PalanqueeEleve(models.Model):
    APTITUDE_CHOICES = [
        ('PE12', 'PE12'),
        ('PE20', 'PE20'),
        ('PA20', 'PA20'),
        ('PE40', 'PE40'),
        ('PA40', 'PA40'),
        ('PA60', 'PA60'),
        ('GP', 'GP'),
        ('E1', 'E1'),
        ('E2', 'E2'),
        ('E3', 'E3'),
        ('E4', 'E4'),
    ]
    palanquee = models.ForeignKey('Palanquee', on_delete=models.CASCADE)
    eleve = models.ForeignKey('Adherent', on_delete=models.CASCADE)
    aptitude = models.CharField(max_length=10, choices=APTITUDE_CHOICES, blank=True)
    class Meta:
        unique_together = ('palanquee', 'eleve')

class EvaluationExercice(models.Model):
    RAISON_NON_REALISE_CHOICES = [
        ('temps', 'A court de temps'),
        ('apprehension', 'Apprehension'),
        ('refus', "Refus de l'eleve"),
        ('autre', 'Autre'),
    ]
    
    palanquee = models.ForeignKey(Palanquee, on_delete=models.CASCADE, related_name='evaluations_exercices', null=True, blank=True)
    eleve = models.ForeignKey(Adherent, on_delete=models.CASCADE, related_name='evaluations_exercices_recues', limit_choices_to={'statut': 'eleve'})
    exercice = models.ForeignKey(Exercice, on_delete=models.CASCADE, related_name='evaluations')
    encadrant = models.ForeignKey(Adherent, on_delete=models.SET_NULL, null=True, blank=True, related_name='evaluations_exercices_donnees', limit_choices_to={'statut': 'encadrant'})
    note = models.IntegerField(choices=[(1, 'Non maitrise'), (2, "En cours d'acquisition"), (3, 'Maitrise')], null=True, blank=True)
    raison_non_realise = models.CharField(max_length=20, choices=RAISON_NON_REALISE_CHOICES, blank=True, null=True, verbose_name="Raison de non realisation")
    commentaire = models.TextField(blank=True)
    date_evaluation = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = "Evaluation exercice"
        verbose_name_plural = "Evaluations exercices"
    
    def __str__(self):
        if self.note:
            return f"{self.eleve.nom_complet} - {self.exercice.nom} : {self.note} etoiles"
        else:
            return f"{self.eleve.nom_complet} - {self.exercice.nom} : Non realise"

class ModeleMailSeance(models.Model):
    nom = models.CharField(max_length=100, unique=True)
    objet = models.CharField(max_length=255)
    contenu = models.TextField()
    date_creation = models.DateTimeField(auto_now_add=True)
    auteur = models.ForeignKey(get_user_model(), on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        verbose_name = "Modèle de mail séance"
        verbose_name_plural = "Modèles de mail séance"
        ordering = ["-date_creation"]

    def __str__(self):
        return self.nom


class CorpsMailPdfPalanquees(models.Model):
    """
    Corps HTML du mail (sans signature) envoyé avec les PDF de palanquée aux encadrants.
    Un seul enregistrement (pk=1) sert de modèle mémorisé pour toutes les séances.
    """
    corps_html = models.TextField(
        blank=True,
        default='',
        verbose_name='Corps du message (HTML)',
        help_text='Syntaxe Django possible : {{ palanquee }}, {{ seance }} '
        '(ex. palanquee.encadrant.prenom, palanquee.nom, seance.date).',
    )

    class Meta:
        verbose_name = 'Corps du mail PDF palanquées (mémorisé)'
        verbose_name_plural = verbose_name

    def __str__(self):
        return 'Corps mail PDF palanquées'

    @classmethod
    def get_singleton(cls):
        obj, _ = cls.objects.get_or_create(pk=1, defaults={'corps_html': ''})
        return obj


class HistoriqueMailSeance(models.Model):
    seance = models.ForeignKey('Seance', on_delete=models.CASCADE, related_name='mails_envoyes')
    objet = models.CharField(max_length=255)
    contenu = models.TextField()
    destinataires = models.TextField(help_text="Liste des emails séparés par des virgules")
    fichiers = models.TextField(blank=True, help_text="Noms des fichiers joints, séparés par des virgules")
    date_envoi = models.DateTimeField(auto_now_add=True)
    auteur = models.ForeignKey(get_user_model(), on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        verbose_name = "Historique mail séance"
        verbose_name_plural = "Historique mails séance"
        ordering = ["-date_envoi"]

    def __str__(self):
        return f"{self.objet} ({self.date_envoi:%d/%m/%Y %H:%M})"

class ModeleMailAdherents(models.Model):
    nom = models.CharField(max_length=100)
    objet = models.CharField(max_length=255)
    contenu = models.TextField()
    date_creation = models.DateTimeField(auto_now_add=True)
    auteur = models.ForeignKey(get_user_model(), on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        verbose_name = "Modèle de mail adhérents"
        verbose_name_plural = "Modèles de mail adhérents"
        ordering = ["-date_creation"]
        constraints = [
            models.UniqueConstraint(
                fields=['nom', 'auteur'],
                name='unique_modele_mail_adherents_nom_auteur',
            ),
        ]

    def __str__(self):
        return self.nom

class HistoriqueMailAdherents(models.Model):
    objet = models.CharField(max_length=255)
    contenu = models.TextField()
    destinataires = models.TextField(help_text="Liste des emails séparés par des virgules")
    fichiers = models.TextField(blank=True, help_text="Noms des fichiers joints, séparés par des virgules")
    date_envoi = models.DateTimeField(auto_now_add=True)
    auteur = models.ForeignKey(get_user_model(), on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        verbose_name = "Historique mail adhérents"
        verbose_name_plural = "Historique mails adhérents"
        ordering = ["-date_envoi"]

    def __str__(self):
        return f"{self.objet} ({self.date_envoi:%d/%m/%Y %H:%M})"

class JetonAssistant(models.Model):
    """Jeton personnel d'accès à l'API assistant. Seule l'empreinte est conservée."""

    utilisateur = models.ForeignKey(
        get_user_model(),
        on_delete=models.CASCADE,
        related_name="jetons_assistant",
        verbose_name="Utilisateur",
    )
    libelle = models.CharField(
        max_length=100,
        blank=True,
        verbose_name="Libellé",
        help_text="Ex. : Cursor de Valérie",
    )
    empreinte = models.CharField(max_length=64, unique=True, editable=False)
    date_creation = models.DateTimeField(auto_now_add=True)
    dernier_usage = models.DateTimeField(null=True, blank=True)
    revoque = models.BooleanField(default=False, verbose_name="Révoqué")

    class Meta:
        verbose_name = "Jeton assistant"
        verbose_name_plural = "Jetons assistant"
        ordering = ["-date_creation"]

    def __str__(self):
        if self.libelle:
            return f"{self.utilisateur} — {self.libelle}"
        if self.date_creation:
            return f"{self.utilisateur} — {self.date_creation:%d/%m/%Y}"
        return str(self.utilisateur)

    @staticmethod
    def empreinte_de(clair):
        import hashlib
        return hashlib.sha256(clair.encode("utf-8")).hexdigest()

    def definir_nouveau_jeton(self):
        import secrets
        clair = secrets.token_urlsafe(32)
        self.empreinte = self.empreinte_de(clair)
        return clair


class ListeDiffusion(models.Model):
    nom = models.CharField(max_length=100, verbose_name="Nom de la liste")
    adherents = models.ManyToManyField(Adherent, related_name='listes_diffusion', verbose_name="Adhérents")
    date_creation = models.DateTimeField(auto_now_add=True)
    auteur = models.ForeignKey(get_user_model(), on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        verbose_name = "Liste de diffusion"
        verbose_name_plural = "Listes de diffusion"
        ordering = ["nom"]
        constraints = [
            models.UniqueConstraint(
                fields=['nom', 'auteur'],
                name='unique_liste_diffusion_nom_auteur',
            ),
        ]

    def __str__(self):
        return f"{self.nom} ({self.adherents.count()} adhérent(s))"

# Privacy notice (template)

Text for the privacy page of a Peritus deployment, in English and French. Replace the
`{placeholders}` with the operator's details and the values of `GET /privacy`, and remove
the sentences that do not apply. German and Italian versions should be translated from
the final text and reviewed. See [privacy.md](privacy.md) for the reasoning.

---

## English

**Privacy**

This service is operated by {operator}, {address}. Contact for data protection:
{contact}.

**What we do with your data.** We use the values you type and the files you upload only
to compute the result you asked for. We do not store them: they stay in the server's
memory during your request and are deleted when it ends. We keep no log of what you type
or upload, and we do not use your data to train any model. There is no account and no
tracking.

**Where.** The service is hosted in {hosting_location}.

**Automatic pre-fill.** If you use pre-fill from a sentence or a document, its text is
sent to {model_provider}, which processes it in {model_data_location} to suggest values
for the form. Nothing is computed before you confirm the values. Computations on
confirmed values do not send your data to a model{explanation_clause}.

**Technical data.** To protect the service from abuse, we count requests per address
or per API key for one minute, in memory only.

**Your rights.** You can ask us what data we hold about you and ask for its deletion.
Since we keep no content, we usually hold nothing. Write to {contact}. You can also
contact the Federal Data Protection and Information Commissioner (FDPIC).

Last updated: {date}.

---

## Français

**Protection des données**

Ce service est exploité par {operator}, {address}. Contact pour la protection des
données : {contact}.

**Ce que nous faisons de vos données.** Nous utilisons les valeurs que vous saisissez et
les fichiers que vous importez uniquement pour calculer le résultat demandé. Nous ne les
conservons pas : elles restent dans la mémoire du serveur pendant votre requête et sont
effacées à la fin de celle-ci. Nous ne tenons aucun journal de ce que vous saisissez ou
importez, et vos données ne servent à entraîner aucun modèle. Il n'y a ni compte, ni
pistage.

**Où.** Le service est hébergé en {hosting_location}.

**Pré-remplissage automatique.** Si vous utilisez le pré-remplissage à partir d'une
phrase ou d'un document, son texte est transmis à {model_provider}, qui le traite en
{model_data_location} pour proposer les valeurs du formulaire. Rien n'est calculé avant
que vous ne confirmiez les valeurs. Les calculs sur des valeurs confirmées n'envoient pas
vos données à un modèle{explanation_clause}.

**Données techniques.** Pour protéger le service contre les abus, nous comptons les
requêtes par adresse ou par clé d'API pendant une minute, en mémoire uniquement.

**Vos droits.** Vous pouvez nous demander quelles données nous détenons sur vous et en
demander l'effacement. Comme nous ne conservons aucun contenu, nous ne détenons en
général rien. Écrivez à {contact}. Vous pouvez aussi vous adresser au Préposé fédéral à
la protection des données et à la transparence (PFPDT).

Dernière mise à jour : {date}.

---

`{explanation_clause}`: if explanations are on, use ", except the explanation in plain
words, which sends the result and your values to the same provider" (fr: ", sauf
l'explication en mots simples, qui transmet le résultat et vos valeurs au même
fournisseur").

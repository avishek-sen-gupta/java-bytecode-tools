<%@ taglib uri="http://java.sun.com/jsf/html" prefix="h" %>
<html>
<body>
  <h:outputText value="#{elFixture.title}" />
  <h:commandButton action="#{elFixture.inheritedAction}" value="Inherited" />
  <h:dataTable value="#{elFixture.rows}" var="row">
    <h:column><h:outputText value="#{row.label}" /></h:column>
  </h:dataTable>
  <h:outputText value="#{elFixture.rows[0].label}" />
  <h:commandButton action="#{elFixture.rows[0].delete}" value="Delete" />
  <h:outputText value="#{elFixture.attrs['k']}" />
  <h:outputText value="#{elFixture.class}" />
  <h:commandButton action="#{elFixture.remove(1)}" value="Remove" />
</body>
</html>

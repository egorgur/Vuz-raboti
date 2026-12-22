<?xml version="1.0" encoding="UTF-8"?>
<xsl:stylesheet version="1.0"
    xmlns:xsl="http://www.w3.org/1999/XSL/Transform"
    xmlns:o="http://example.com/order" exclude-result-prefixes="o">
  <xsl:output method="html" encoding="UTF-8" indent="yes"/>
  <xsl:template match="/o:Order">
    <html><body>
      <h1>Заказ <xsl:value-of select="o:OrderId"/></h1>
      <p>Клиент: <xsl:value-of select="o:Customer"/>, дата <xsl:value-of select="o:Date"/></p>
      <table border="1">
        <tr><th>Товар</th><th>Кол-во</th><th>Цена</th></tr>
        <xsl:for-each select="o:Items/o:Item">
          <tr><td><xsl:value-of select="o:ProductId"/></td>
              <td><xsl:value-of select="o:Quantity"/></td>
              <td><xsl:value-of select="o:Price"/></td></tr>
        </xsl:for-each>
      </table>
    </body></html>
  </xsl:template>
</xsl:stylesheet>
